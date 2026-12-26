//! Drive the agent-facing view the way an agent will, and report what came back.
//!
//! The crate's unit tests call the handlers directly. This proves the parts
//! those cannot: that the protocol serves them over HTTP, that the interface
//! tree agrees with what was spawned, that a captured frame is real, and that
//! input injected as a message reaches a system that reads it.
//!
//! It prints `AGENT ok …` on success. The marker is the verdict rather than the
//! exit status, because a Bevy process can take a signal in driver teardown
//! after a clean exit.

use bevy::app::ScheduleRunnerPlugin;
use bevy::camera::RenderTarget;
use bevy::image::Image;
use bevy::prelude::*;
use bevy::remote::http::RemoteHttpPlugin;
use bevy::render::render_resource::TextureFormat;
use bevy::window::{ExitCondition, WindowEvent};
use serde_json::{Value, json};
use std::sync::{Mutex, mpsc};
use std::time::{Duration, Instant};

use agent_view::{AgentSnapshot, AgentViewPlugin, CaptureTarget};

/// The frame the camera renders into. Small on purpose: this proves the path,
/// and a larger frame only costs software-rasteriser time.
const FRAME: (u32, u32) = (320, 180);

/// A port nobody else is likely to hold. The protocol's default is fixed, and
/// two apps sharing a machine collide on it.
const PORT: u16 = 15799;

/// Set by a system reading injected input, and published into the snapshot.
#[derive(Resource, Default)]
struct Clicks(u32);

/// Buttons actually pressed, by label. Not a count: a click method that can
/// press *a* button proves nothing a menu game needs, which is that the button
/// you named is the one that went down.
#[derive(Resource, Default)]
struct Pressed(Vec<String>);

fn main() {
    let (done_tx, done_rx) = mpsc::channel::<String>();

    // The prober runs beside the app: the app owns the main thread, as Bevy
    // requires, and a thread drives the protocol against it.
    std::thread::spawn(move || {
        let outcome = match probe() {
            Ok(summary) => format!("AGENT ok {summary}"),
            Err(err) => format!("AGENT FAILED {err}"),
        };
        let _ = done_tx.send(outcome);
    });

    // No window and no winit: there is no display in the container, and the
    // camera renders into an image instead, which is also what makes the frame
    // reproducible rather than dependent on a compositor.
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
    .add_plugins(ScheduleRunnerPlugin::run_loop(Duration::from_secs_f64(
        1.0 / 60.0,
    )))
    .add_plugins((AgentViewPlugin, RemoteHttpPlugin::default().with_port(PORT)))
    .init_resource::<Clicks>()
    .init_resource::<Pressed>()
    .insert_resource(Finish(Mutex::new(done_rx)))
    .add_systems(Startup, setup)
    .add_systems(Update, (count_clicks, publish_snapshot, finish));

    app.run();
}

/// A `Receiver` is `Send` but not `Sync`, and a resource must be both. The
/// mutex is never contended: one system reads it.
#[derive(Resource)]
struct Finish(Mutex<mpsc::Receiver<String>>);

fn setup(
    mut commands: Commands,
    mut images: ResMut<Assets<Image>>,
    mut target: ResMut<CaptureTarget>,
) {
    let canvas = Image::new_target_texture(FRAME.0, FRAME.1, TextureFormat::Bgra8UnormSrgb, None);
    let handle = images.add(canvas);
    let camera = commands
        .spawn((
            Camera2d,
            Camera {
                clear_color: ClearColorConfig::Custom(Color::srgb(0.05, 0.05, 0.1)),
                ..default()
            },
            RenderTarget::Image(handle.clone().into()),
        ))
        .id();
    // The capture method photographs whatever the game designates, so a
    // headless app is not a special case in the plugin.
    *target = CaptureTarget::Image(handle);
    // A named node with text: the interface tree has to report a label and a
    // rect, and a tree that reports neither proves nothing.
    commands.spawn((
        Name::new("hud-root"),
        // Without this the node belongs to the default UI camera, which is the
        // primary window's — and there is no window here, so layout never runs
        // and the tree reports nothing.
        UiTargetCamera(camera),
        Node {
            width: Val::Px(240.0),
            height: Val::Px(64.0),
            ..default()
        },
        BackgroundColor(Color::srgb(0.2, 0.5, 0.9)),
        children![(Name::new("hud-label"), Text::new("SCORE 0"))],
    ));

    // Two buttons, because one proves only that something was pressed. The
    // label lives on a child node, which is the ordinary shape of a Bevy button
    // and the case that matters: a press addressed by text lands on the text
    // node, and only reaches the button because the event propagates.
    //
    // No `Button` marker: in 0.20 it is a deprecated alias for a private type
    // and `ui_widgets::Button` is behind another feature. Picking hits any node
    // with a rect, so the marker buys this fixture nothing it needs.
    for (name, label, top) in [
        ("start-button", "Start", 80.0),
        ("quit-button", "Quit", 128.0),
    ] {
        commands
            .spawn((
                Name::new(name),
                UiTargetCamera(camera),
                Node {
                    position_type: PositionType::Absolute,
                    top: Val::Px(top),
                    width: Val::Px(120.0),
                    height: Val::Px(40.0),
                    ..default()
                },
                BackgroundColor(Color::srgb(0.3, 0.3, 0.35)),
                children![Text::new(label)],
            ))
            .observe(
                move |_: On<PointerClick>, mut pressed: ResMut<Pressed>| {
                    pressed.0.push(label.to_string());
                },
            );
    }
}

/// Read injected input the way game code does: as messages.
///
/// Bevy clears input *resources* every frame, so a resource write from outside
/// is gone before any system sees it. A message is queued and delivered.
fn count_clicks(mut events: MessageReader<WindowEvent>, mut clicks: ResMut<Clicks>) {
    for event in events.read() {
        if let WindowEvent::MouseButtonInput(input) = event
            && input.state.is_pressed()
        {
            clicks.0 += 1;
        }
    }
}

fn publish_snapshot(
    mut snapshot: ResMut<AgentSnapshot>,
    clicks: Res<Clicks>,
    pressed: Res<Pressed>,
) {
    snapshot.set("input", json!({ "clicks": clicks.0 }));
    snapshot.set("buttons", json!({ "pressed": pressed.0 }));
}

fn finish(finish: Res<Finish>, mut exit: MessageWriter<AppExit>) {
    let Ok(rx) = finish.0.lock() else {
        return;
    };
    if let Ok(outcome) = rx.try_recv() {
        println!("{outcome}");
        exit.write(if outcome.starts_with("AGENT ok") {
            AppExit::Success
        } else {
            AppExit::error()
        });
    }
}

// ----------------------------------------------------------------- the prober

fn rpc(method: &str, params: Value) -> Result<Value, String> {
    let body = json!({"jsonrpc": "2.0", "id": 1, "method": method, "params": params});
    let response: Value = ureq::post(&format!("http://127.0.0.1:{PORT}/"))
        .send_json(&body)
        .map_err(|e| format!("{method}: {e}"))?
        .body_mut()
        .read_json()
        .map_err(|e| format!("{method}: decoding response: {e}"))?;
    if let Some(error) = response.get("error") {
        return Err(format!("{method}: {error}"));
    }
    response
        .get("result")
        .cloned()
        .ok_or_else(|| format!("{method}: response carried neither result nor error"))
}

/// Poll until a predicate holds, or give up.
///
/// Never a fixed sleep: the app starts asynchronously, a screenshot lands a
/// frame or more after it is asked for, and a delay long enough to be safe on a
/// slow machine wastes the time on every fast one.
fn until<T>(what: &str, mut attempt: impl FnMut() -> Result<T, String>) -> Result<T, String> {
    let deadline = Instant::now() + Duration::from_secs(30);
    let mut last = String::new();
    while Instant::now() < deadline {
        match attempt() {
            Ok(value) => return Ok(value),
            Err(err) => last = err,
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    Err(format!("timed out waiting for {what}: {last}"))
}

fn probe() -> Result<String, String> {
    until("the protocol to answer", || rpc("studio.snapshot", json!({})))?;

    // 1. The interface, as rows rather than an image.
    let ui = until("the interface tree to report the hud", || {
        let value = rpc("studio.ui", json!({}))?;
        let nodes = value["nodes"].as_array().cloned().unwrap_or_default();
        let named = |name: &str| {
            nodes
                .iter()
                .find(|n| n["name"].as_str() == Some(name))
                .cloned()
        };
        // The failure message lists what the tree did report: "absent" alone
        // cannot distinguish an empty tree from a renamed node.
        let present = || {
            nodes
                .iter()
                .map(|n| format!("{}/{}", n["name"], n["visible"]))
                .collect::<Vec<_>>()
                .join(",")
        };
        let root = named("hud-root")
            .ok_or_else(|| format!("hud-root absent; tree holds [{}]", present()))?;
        let label = named("hud-label")
            .ok_or_else(|| format!("hud-label absent; tree holds [{}]", present()))?;
        if root["rect"]["width"].as_f64().unwrap_or(0.0) <= 0.0 {
            return Err("hud-root has no width".to_string());
        }
        if label["text"].as_str() != Some("SCORE 0") {
            return Err(format!("hud-label text was {:?}", label["text"]));
        }
        Ok(nodes.len())
    })?;

    // 2. Input as a message, which is the only way in that survives a frame.
    // An `Entity` crosses the protocol as its u64 bits (index in the low half,
    // generation in the high), not as a struct. There is no window here and the
    // field is only carried through to the reader, so the placeholder is honest
    // about naming no window.
    let press = json!({
        "message": "bevy_window::event::WindowEvent",
        "value": {
            "MouseButtonInput": {
                "button": "Left",
                "state": "Pressed",
                "window": u64::MAX
            }
        }
    });
    rpc("world.write_message", press)?;
    let clicks = until("the injected click to reach a system", || {
        let value = rpc("studio.snapshot", json!({}))?;
        match value["sections"]["input"]["clicks"].as_u64() {
            Some(n) if n > 0 => Ok(n),
            other => Err(format!("clicks was {other:?}")),
        }
    })?;

    // 3. A button, pressed by the name the game gave it. This is the whole
    // interaction surface of a menu-driven game, so "the agent can read the UI"
    // is only half an answer.
    rpc("studio.click", json!({ "name": "start-button" }))?;
    until("the named button to report a press", || {
        let value = rpc("studio.snapshot", json!({}))?;
        match value["sections"]["buttons"]["pressed"].as_array() {
            Some(pressed) if pressed.iter().any(|p| p == "Start") => Ok(()),
            other => Err(format!("pressed was {other:?}")),
        }
    })?;

    // 4. The same by label, which lands on the text node and reaches the button
    // only because the event propagates. A click method that worked on bare
    // nodes and not on labelled buttons would pass step 3 and be useless.
    rpc("studio.click", json!({ "text": "Quit" }))?;
    let pressed = until("the labelled button to report a press", || {
        let value = rpc("studio.snapshot", json!({}))?;
        match value["sections"]["buttons"]["pressed"].as_array() {
            Some(pressed) if pressed.iter().any(|p| p == "Quit") => Ok(pressed.len()),
            other => Err(format!("pressed was {other:?}")),
        }
    })?;

    // 5. A name nobody spawned is an error, not a silent no-op. A click method
    // that returns success for a button that is not there reports a passing
    // scenario for a menu that never opened.
    let missing = rpc("studio.click", json!({ "name": "no-such-button" }));
    if missing.is_ok() {
        return Err("clicking a node that does not exist succeeded".to_string());
    }

    // 6. A frame, and the verdict on whether it is worth looking at.
    rpc("studio.capture", json!({ "path": "tmp/agent-frame.png" }))?;
    let frame = until("a captured frame", || rpc("studio.frame", json!({})))?;
    if frame["blank"].as_bool().unwrap_or(true) {
        return Err(format!(
            "captured frame is blank: {} distinct value(s)",
            frame["distinct"]
        ));
    }

    Ok(format!(
        "ui_nodes={ui} clicks={clicks} pressed={pressed} frame={}x{} distinct={}",
        frame["width"], frame["height"], frame["distinct"]
    ))
}
