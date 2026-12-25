//! A fixed 3D scene rendered headlessly to a file, so the software-render path
//! can be *measured* rather than assumed byte-stable.
//!
//! Nothing here moves, is random, or depends on wall-clock time: the only
//! inputs that can change the pixels are the renderer, the CPU capabilities
//! lavapipe compiled its shaders against, and whatever those shaders were
//! fetched from in Mesa's cache. That is the point — the scene is the constant,
//! so a differing output file names one of those three as the variable.
//!
//! It prints `RENDER ok path=… caps=… vector_width=… distinct=…` and the
//! capabilities come from the process environment rather than from a constant,
//! because a pin that silently failed to reach the container must show up in
//! the report instead of being assumed.
//!
//! A uniform frame is a failure, never a pass. N identical blank frames look
//! exactly like N identical correct frames to a byte comparison, and that is
//! the way this measurement could lie.

use bevy::app::ScheduleRunnerPlugin;
use bevy::camera::RenderTarget;
use bevy::image::Image;
use bevy::prelude::*;
use bevy::render::render_resource::TextureFormat;
use bevy::render::view::screenshot::{Screenshot, ScreenshotCaptured, save_to_disk};
use bevy::window::ExitCondition;
use std::collections::HashSet;
use std::time::Duration;

/// Large enough that a lit, shaded surface covers thousands of pixels — a
/// 64x64 thumbnail can hide a shading difference in rounding — and small enough
/// that a software rasteriser finishes a frame in milliseconds.
const FRAME: (u32, u32) = (640, 360);

/// Render pipelines are compiled asynchronously, and a frame captured before
/// the pipeline is ready is empty. Waiting a fixed number of frames keeps the
/// *captured* frame at a fixed point in the app's life, which a "capture once
/// something is ready" rule would not; the blank verdict catches the case where
/// the wait was still too short, rather than letting it pass as stable.
const WARMUP_FRAMES: u32 = 90;

/// Frames to wait before capturing, overridable so the blank-frame guard can
/// be shown to fire: `--warmup 0` photographs the frame before the pipelines
/// exist, which is the degenerate case a byte comparison alone would call
/// perfectly stable.
#[derive(Resource)]
struct Warmup(u32);

/// A run that has neither captured nor failed by here is hung, and a hung run
/// must end as a failure rather than as a missing file somebody has to explain.
const GIVE_UP_FRAMES: u32 = 1200;

#[derive(Resource)]
struct Output(String);

#[derive(Resource, Default)]
struct Capture {
    requested: bool,
    /// Distinct pixel values in the captured frame, once it arrives.
    distinct: Option<usize>,
}

fn main() {
    let mut args = std::env::args().skip(1);
    let mut out = "tmp/render-fixture.png".to_string();
    let mut warmup = WARMUP_FRAMES;
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--out" => {
                out = args.next().unwrap_or_else(|| {
                    eprintln!("RENDER FAILED --out needs a path");
                    std::process::exit(2);
                });
            }
            "--warmup" => {
                warmup = args
                    .next()
                    .and_then(|value| value.parse().ok())
                    .unwrap_or_else(|| {
                        eprintln!("RENDER FAILED --warmup needs a frame count");
                        std::process::exit(2);
                    });
            }
            _ => {}
        }
    }
    if let Some(parent) = std::path::Path::new(&out).parent() {
        let _ = std::fs::create_dir_all(parent);
    }

    let mut app = App::new();
    app.add_plugins(
        DefaultPlugins
            .set(WindowPlugin {
                primary_window: None,
                exit_condition: ExitCondition::DontExit,
                ..default()
            })
            .build()
            .disable::<bevy::winit::WinitPlugin>(),
    )
    // A fixed loop period rather than the default spin: the frame budget has no
    // effect on a static scene's pixels, and spinning burns 32 cores while the
    // measurement runs the same app ten times over.
    .add_plugins(ScheduleRunnerPlugin::run_loop(Duration::from_secs_f64(
        1.0 / 60.0,
    )))
    .insert_resource(Output(out))
    .insert_resource(Warmup(warmup))
    .init_resource::<Capture>()
    .add_systems(Startup, setup)
    .add_systems(Update, (capture, finish).chain());

    app.run();
}

fn setup(
    mut commands: Commands,
    mut images: ResMut<Assets<Image>>,
    mut meshes: ResMut<Assets<Mesh>>,
    mut materials: ResMut<Assets<StandardMaterial>>,
) {
    // The camera renders into an image, not a window: there is no display in
    // the container, and an image target is also the only target whose contents
    // do not depend on a compositor.
    let canvas = Image::new_target_texture(FRAME.0, FRAME.1, TextureFormat::Bgra8UnormSrgb, None);
    let handle = images.add(canvas);
    commands.spawn((
        Camera3d::default(),
        Camera {
            clear_color: ClearColorConfig::Custom(Color::srgb(0.02, 0.03, 0.06)),
            ..default()
        },
        RenderTarget::Image(handle.clone().into()),
        Transform::from_xyz(2.6, 2.0, 3.4).looking_at(Vec3::ZERO, Vec3::Y),
    ));
    commands.insert_resource(Rendered(handle));

    // Opaque, lit geometry only. A transparent pass sorts by distance, and two
    // surfaces at equal depth have no defined order — the same unstable
    // z-ordering Bevy had to fix before its own screenshots repeated (PR 16488).
    // Three different primitives exercise three mesh codegen paths rather than
    // one, and a rough and a smooth material exercise the PBR branch that a
    // flat-shaded quad would skip.
    let sphere = meshes.add(Sphere::new(0.8).mesh().ico(5).unwrap());
    let cuboid = meshes.add(Cuboid::new(1.2, 1.2, 1.2));
    let plane = meshes.add(Plane3d::default().mesh().size(8.0, 8.0));
    let metal = materials.add(StandardMaterial {
        base_color: Color::srgb(0.85, 0.42, 0.18),
        perceptual_roughness: 0.25,
        metallic: 0.9,
        ..default()
    });
    let matte = materials.add(StandardMaterial {
        base_color: Color::srgb(0.25, 0.55, 0.85),
        perceptual_roughness: 0.85,
        ..default()
    });
    let floor = materials.add(StandardMaterial {
        base_color: Color::srgb(0.45, 0.45, 0.47),
        perceptual_roughness: 0.6,
        ..default()
    });
    commands.spawn((
        Mesh3d(sphere),
        MeshMaterial3d(metal),
        Transform::from_xyz(-0.9, 0.8, 0.0),
    ));
    commands.spawn((
        Mesh3d(cuboid),
        MeshMaterial3d(matte),
        Transform::from_xyz(0.9, 0.6, 0.0).with_rotation(Quat::from_rotation_y(0.6)),
    ));
    commands.spawn((Mesh3d(plane), MeshMaterial3d(floor)));
    commands.spawn((
        DirectionalLight {
            illuminance: 9_000.0,
            shadow_maps_enabled: true,
            ..default()
        },
        Transform::from_xyz(3.0, 6.0, 2.0).looking_at(Vec3::ZERO, Vec3::Y),
    ));
}

/// The image the camera draws into, kept alive and photographed later.
#[derive(Resource)]
struct Rendered(Handle<Image>);

fn capture(
    mut commands: Commands,
    frames: Res<bevy::diagnostic::FrameCount>,
    target: Res<Rendered>,
    out: Res<Output>,
    warmup: Res<Warmup>,
    mut capture: ResMut<Capture>,
) {
    if capture.requested || frames.0 < warmup.0 {
        return;
    }
    capture.requested = true;
    // Two observers on one request: the engine's own writer, which owns PNG
    // encoding, and the verdict, which is the only part agent_view keeps
    // private. Reimplementing the writer here would be a second encoder to keep
    // in step with the first.
    commands
        .spawn(Screenshot::image(target.0.clone()))
        .observe(save_to_disk(out.0.clone()))
        .observe(
            |captured: On<ScreenshotCaptured>, mut capture: ResMut<Capture>| {
                capture.distinct = Some(distinct_values(&captured.image));
            },
        );
}

/// How many distinct pixel values a frame holds, counted only far enough to
/// answer "is this frame uniform": a 4K frame's every pixel costs more to visit
/// than the capture did, and two values already settle the question.
fn distinct_values(image: &Image) -> usize {
    let Some(data) = image.data.as_ref() else {
        return 0;
    };
    let pixels = (image.width().max(1) * image.height().max(1)) as usize;
    let stride = (data.len() / pixels).max(1);
    let mut seen = HashSet::new();
    for pixel in data.chunks_exact(stride) {
        seen.insert(pixel.to_vec());
        if seen.len() > 64 {
            break;
        }
    }
    seen.len()
}

fn finish(
    frames: Res<bevy::diagnostic::FrameCount>,
    capture: Res<Capture>,
    out: Res<Output>,
    mut exit: MessageWriter<AppExit>,
) {
    let Some(distinct) = capture.distinct else {
        if frames.0 > GIVE_UP_FRAMES {
            println!("RENDER FAILED no frame captured after {} frames", frames.0);
            exit.write(AppExit::error());
        }
        return;
    };
    let caps = std::env::var("GALLIUM_OVERRIDE_CPU_CAPS").unwrap_or_else(|_| "unset".to_string());
    let width = std::env::var("LP_NATIVE_VECTOR_WIDTH").unwrap_or_else(|_| "unset".to_string());
    if distinct <= 1 {
        println!("RENDER FAILED blank frame caps={caps} vector_width={width}");
        exit.write(AppExit::error());
        return;
    }
    println!(
        "RENDER ok path={} size={}x{} caps={caps} vector_width={width} distinct={distinct}",
        out.0, FRAME.0, FRAME.1,
    );
    exit.write(AppExit::Success);
}
