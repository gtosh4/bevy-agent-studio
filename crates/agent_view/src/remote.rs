//! The remote-protocol half: the methods, the capture, the interface tree.
//!
//! Behind the `remote` feature, because everything here needs `bevy_remote`,
//! `bevy_ui` and `bevy_render`. See [`crate::AgentSnapshot`] for the half that
//! does not.

use crate::AgentSnapshot;
use crate::click::{PendingRelease, click_handler, release_pending};
use bevy::ecs::hierarchy::ChildOf;
use bevy::ecs::system::In;
use bevy::prelude::*;
use bevy::remote::{BrpError, BrpResult, RemotePlugin, error_codes};
use bevy::render::view::screenshot::{Screenshot, ScreenshotCaptured};
use bevy::ui::{ComputedNode, UiGlobalTransform};
use serde_json::{Value, json};

/// Wire the agent-facing view into an app.
///
/// Adds [`RemotePlugin`] with this crate's methods registered. The HTTP
/// transport is deliberately **not** added here: a game decides whether to open
/// a port, and on which one, because two apps sharing a machine collide on the
/// protocol's fixed render port.
pub struct AgentViewPlugin;

impl Plugin for AgentViewPlugin {
    fn build(&self, app: &mut App) {
        app.init_resource::<AgentSnapshot>()
            .init_resource::<LastCapture>()
            .init_resource::<CaptureTarget>()
            .init_resource::<PendingRelease>()
            // Handlers are systems, so they see the world the same way game code
            // does. `with_method_main` is the public entry point; the crate's own
            // doc example shows a `with_method` that is private and, because the
            // doc block is `ignore`, never compiled.
            .add_plugins(
                RemotePlugin::default()
                    .with_method_main("studio.snapshot", snapshot_handler)
                    .with_method_main("studio.ui", ui_handler)
                    .with_method_main("studio.click", click_handler)
                    .with_method_main("studio.capture", capture_handler)
                    .with_method_main("studio.frame", frame_handler),
            )
            // `First`, so the release is already queued when picking reads its
            // input in `PreUpdate`. See `click::PendingRelease` for why it
            // cannot go in the same frame as the press.
            .add_systems(First, release_pending);
    }
}

fn snapshot_handler(
    In(_): In<Option<Value>>,
    snapshot: Res<AgentSnapshot>,
    frames: Res<bevy::diagnostic::FrameCount>,
    time: Res<Time>,
) -> BrpResult {
    // Frame and elapsed time are always present: an agent comparing two
    // snapshots needs to know whether the game advanced between them, and a
    // game that forgot to publish a section would otherwise look frozen.
    Ok(json!({
        "frame": frames.0,
        "elapsed_secs": time.elapsed_secs(),
        "sections": Value::Object(snapshot.sections().clone()),
    }))
}

/// One interface node, in the coordinate space a screenshot uses.
fn ui_handler(
    In(_): In<Option<Value>>,
    // `UiGlobalTransform`, not `GlobalTransform`: Bevy 0.20 gives UI nodes their
    // own 2D affine, and querying the 3D one matches no UI entity at all — an
    // empty tree rather than a compile error, which reads as "the UI never
    // spawned".
    nodes: Query<(
        Entity,
        &ComputedNode,
        &UiGlobalTransform,
        &InheritedVisibility,
        Option<&Name>,
        Option<&Text>,
        Option<&ChildOf>,
    )>,
) -> BrpResult {
    let mut rows = Vec::new();
    for (entity, node, transform, visibility, name, text, parent) in &nodes {
        // A zero-sized node occupies nothing, so it has no rect to report and
        // no place in a tree meant to describe a frame. Invisible nodes are
        // reported with the flag instead of dropped: "the node is hidden" and
        // "the node does not exist" are different answers, and silently
        // collapsing them is how an agent concludes its UI never spawned.
        if node.is_empty() {
            continue;
        }
        // `ComputedNode::size` is physical pixels and the transform places the
        // node's centre, so the rect is the centre expanded by half the size.
        // Reporting it in physical pixels is what lets a rect be compared with,
        // or clicked in, a captured frame without a scale-factor conversion the
        // caller has to get right.
        let centre = transform.translation;
        let half = node.size() * 0.5;
        let min = centre - half;
        rows.push(json!({
            "entity": entity.to_bits(),
            "parent": parent.map(|p| p.parent().to_bits()),
            "name": name.map(Name::as_str),
            "text": text.map(|t| t.0.as_str()),
            "visible": visibility.get(),
            "rect": {
                "x": min.x,
                "y": min.y,
                "width": node.size().x,
                "height": node.size().y,
            },
        }));
    }
    Ok(json!({ "nodes": rows }))
}

/// What `studio.capture` photographs.
///
/// A headless game has no window, and asking the renderer for one yields
/// nothing. A game that renders into an image sets this to that image, and the
/// same method then works with or without a display — which matters because the
/// deterministic software-render path is the headless one.
#[derive(Resource, Default, Debug, Clone)]
pub enum CaptureTarget {
    #[default]
    PrimaryWindow,
    Image(Handle<Image>),
}

/// The last frame captured, and whether it is worth looking at.
#[derive(Resource, Default, Debug)]
pub struct LastCapture {
    /// Where the PNG was written, once it has been.
    pub path: Option<String>,
    pub width: u32,
    pub height: u32,
    /// How many distinct pixel values the frame contains.
    pub distinct: usize,
    /// A frame with one distinct value is blank: the renderer produced nothing
    /// worth looking at, whatever the process exit status said.
    pub blank: bool,
}

fn capture_handler(
    In(params): In<Option<Value>>,
    mut commands: Commands,
    mut last: ResMut<LastCapture>,
    target: Res<CaptureTarget>,
) -> BrpResult {
    let path = params
        .as_ref()
        .and_then(|p| p.get("path"))
        .and_then(Value::as_str)
        .unwrap_or("tmp/frame.png")
        .to_string();

    // Capture is asynchronous: the renderer answers a frame or more later, so
    // this records the request and `studio.frame` reports the result. Pretending
    // otherwise would mean returning a path to a file that does not exist yet.
    *last = LastCapture::default();
    let observed = path.clone();
    let screenshot = match target.clone() {
        CaptureTarget::PrimaryWindow => Screenshot::primary_window(),
        CaptureTarget::Image(handle) => Screenshot::image(handle),
    };
    commands.spawn(screenshot).observe(
        move |captured: On<ScreenshotCaptured>, mut last: ResMut<LastCapture>| {
            record_capture(&captured, &observed, &mut last);
        },
    );

    Ok(json!({ "requested": path }))
}

/// Measure a captured frame and write it to disk.
///
/// Separated from the observer so it can be tested without a renderer.
fn record_capture(captured: &ScreenshotCaptured, path: &str, last: &mut LastCapture) {
    let image = &captured.image;
    let Some(data) = image.data.as_ref() else {
        // A captured image with no CPU-side data cannot be judged, and calling
        // it fine would be the failure this check exists to catch.
        *last = LastCapture::default();
        return;
    };
    let width = image.width();
    let height = image.height();
    let stride = (data.len() / (width.max(1) as usize * height.max(1) as usize)).max(1);
    let mut seen = std::collections::HashSet::new();
    for pixel in data.chunks_exact(stride) {
        seen.insert(pixel.to_vec());
        // Two distinct values already prove the frame is not uniform; counting
        // every pixel of a 4K frame to learn that would cost more than the
        // capture did.
        if seen.len() > 64 {
            break;
        }
    }
    if let Some(parent) = std::path::Path::new(path).parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let saved = image
        .clone()
        .try_into_dynamic()
        .ok()
        .and_then(|dynamic| dynamic.save(path).ok())
        .is_some();

    *last = LastCapture {
        path: saved.then(|| path.to_string()),
        width,
        height,
        distinct: seen.len(),
        blank: seen.len() <= 1,
    };
}

fn frame_handler(In(_): In<Option<Value>>, last: Res<LastCapture>) -> BrpResult {
    let Some(path) = last.path.as_ref() else {
        return Err(BrpError {
            code: error_codes::INTERNAL_ERROR,
            message: "no frame captured yet; call studio.capture and let a frame pass".to_string(),
            data: None,
        });
    };
    Ok(json!({
        "path": path,
        "width": last.width,
        "height": last.height,
        "distinct": last.distinct,
        "blank": last.blank,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn frame_without_a_capture_is_an_error_not_an_empty_answer() {
        // An empty answer would read as "the frame is fine"; it has to be an
        // error, because nothing has been rendered to judge.
        let mut app = App::new();
        app.init_resource::<LastCapture>();
        let result = app
            .world_mut()
            .run_system_cached_with(frame_handler, None)
            .expect("handler runs");
        assert!(result.is_err());
    }

    fn image_of(pixels: &[[u8; 4]]) -> bevy::image::Image {
        use bevy::asset::RenderAssetUsages;
        use bevy::render::render_resource::{Extent3d, TextureDimension, TextureFormat};
        let data: Vec<u8> = pixels.iter().flatten().copied().collect();
        bevy::image::Image::new(
            Extent3d {
                width: pixels.len() as u32,
                height: 1,
                depth_or_array_layers: 1,
            },
            TextureDimension::D2,
            data,
            TextureFormat::Rgba8UnormSrgb,
            RenderAssetUsages::default(),
        )
    }

    #[test]
    fn a_uniform_frame_is_blank() {
        // The failure this exists to catch: the process exits cleanly, a PNG is
        // written, and every pixel is the clear colour because nothing rendered.
        let mut last = LastCapture::default();
        let captured = ScreenshotCaptured {
            entity: Entity::PLACEHOLDER,
            image: image_of(&[[9, 9, 9, 255]; 16]),
        };
        record_capture(&captured, "", &mut last);

        assert!(last.blank);
        assert_eq!(last.distinct, 1);
    }

    #[test]
    fn a_frame_with_content_is_not_blank() {
        let mut last = LastCapture::default();
        let mut pixels = [[9u8, 9, 9, 255]; 16];
        pixels[7] = [200, 30, 30, 255];
        let captured = ScreenshotCaptured {
            entity: Entity::PLACEHOLDER,
            image: image_of(&pixels),
        };
        record_capture(&captured, "", &mut last);

        assert!(!last.blank);
        assert_eq!(last.distinct, 2);
        assert_eq!((last.width, last.height), (16, 1));
    }

    #[test]
    fn an_image_without_cpu_data_is_not_reported_as_fine() {
        let mut last = LastCapture::default();
        let mut image = image_of(&[[1, 2, 3, 255]; 4]);
        image.data = None;
        let captured = ScreenshotCaptured {
            entity: Entity::PLACEHOLDER,
            image,
        };
        record_capture(&captured, "", &mut last);

        assert!(last.path.is_none());
        assert_eq!(last.distinct, 0);
    }

    #[test]
    fn snapshot_reports_the_frame_even_with_no_sections() {
        let mut app = App::new();
        app.init_resource::<AgentSnapshot>()
            .init_resource::<bevy::diagnostic::FrameCount>()
            .init_resource::<Time>();
        let value = app
            .world_mut()
            .run_system_cached_with(snapshot_handler, None)
            .expect("handler runs")
            .expect("handler succeeds");
        assert!(value.get("frame").is_some());
        assert_eq!(value["sections"], json!({}));
    }
}
