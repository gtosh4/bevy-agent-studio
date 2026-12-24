//! Environment smoke test.
//!
//! Proves an environment can build Bevy and bring its renderer up with no
//! display attached, then prints the wgpu adapter it selected. Run it in both
//! modes: `--cpu` must report llvmpipe, `--gpu` must report the real GPU.
//!
//! Given `--gltf <file.glb>` it also loads that asset headlessly and reports
//! its named nodes, which is how the greybox pipeline is checked end to end:
//! the socket empties Blender exports have to arrive as nodes the engine can
//! look up by name.

use bevy::app::ScheduleRunnerPlugin;
use bevy::asset::{AssetPlugin, LoadState};
use bevy::gltf::Gltf;
use bevy::prelude::*;
use bevy::render::renderer::RenderAdapterInfo;
use bevy::window::ExitCondition;
use std::path::PathBuf;
use std::time::Duration;

#[derive(Resource)]
struct PendingGltf {
    handle: Handle<Gltf>,
    file: String,
}

fn main() {
    let gltf = std::env::args()
        .skip_while(|a| a != "--gltf")
        .nth(1)
        .map(PathBuf::from);

    // An asset is addressed relative to the asset root, so the file's own
    // directory becomes the root: the fixture takes an arbitrary path. The root
    // is made absolute because Bevy resolves a relative one against
    // CARGO_MANIFEST_DIR under `cargo run`, not against the caller's cwd.
    let (asset_root, asset_file) = match &gltf {
        Some(path) => (
            path.parent()
                .map(|p| {
                    std::fs::canonicalize(if p.as_os_str().is_empty() {
                        std::path::Path::new(".")
                    } else {
                        p
                    })
                    .unwrap_or_else(|_| p.to_path_buf())
                    .to_string_lossy()
                    .into_owned()
                })
                .unwrap_or_else(|| ".".into()),
            path.file_name()
                .map(|f| f.to_string_lossy().into_owned())
                .unwrap_or_default(),
        ),
        None => (".".to_string(), String::new()),
    };

    let mut app = App::new();
    app.add_plugins(
        DefaultPlugins
            .set(WindowPlugin {
                primary_window: None,
                exit_condition: ExitCondition::DontExit,
                ..default()
            })
            .set(AssetPlugin {
                file_path: asset_root,
                ..default()
            })
            .build()
            .disable::<bevy::winit::WinitPlugin>(),
    )
    .add_plugins(ScheduleRunnerPlugin::run_loop(Duration::from_secs_f64(
        1.0 / 60.0,
    )))
    .add_systems(Update, report);

    if !asset_file.is_empty() {
        app.add_systems(Startup, move |mut commands: Commands, assets: Res<AssetServer>| {
            commands.insert_resource(PendingGltf {
                handle: assets.load(asset_file.clone()),
                file: asset_file.clone(),
            });
        })
        .add_systems(Update, report_gltf);
    }

    app.run();
}

/// Reports the asset's named nodes once it finishes loading, and fails loudly
/// rather than hanging when the loader rejects it.
fn report_gltf(
    pending: Option<Res<PendingGltf>>,
    assets: Res<AssetServer>,
    gltfs: Res<Assets<Gltf>>,
    mut exit: MessageWriter<AppExit>,
    mut commands: Commands,
) {
    let Some(pending) = pending else { return };
    match assets.load_state(&pending.handle) {
        LoadState::Loaded => {
            let gltf = gltfs.get(&pending.handle).expect("loaded asset is present");
            let mut names: Vec<&str> = gltf.named_nodes.keys().map(|k| k.as_ref()).collect();
            names.sort_unstable();
            println!(
                "SMOKE gltf file={} meshes={} nodes={} named=[{}]",
                pending.file,
                gltf.meshes.len(),
                gltf.nodes.len(),
                names.join(",")
            );
            commands.remove_resource::<PendingGltf>();
        }
        LoadState::Failed(err) => {
            println!("SMOKE gltf file={} FAILED {err}", pending.file);
            exit.write(AppExit::error());
        }
        _ => {}
    }
}

fn report(
    adapter: Res<RenderAdapterInfo>,
    pending: Option<Res<PendingGltf>>,
    mut frames: Local<u32>,
    mut exit: MessageWriter<AppExit>,
) {
    *frames += 1;
    // An asset load takes more than three frames, and exiting while it is in
    // flight would report success without ever having read the file.
    if pending.is_some() {
        if *frames > 600 {
            println!("SMOKE gltf TIMEOUT after {} frames", *frames);
            exit.write(AppExit::error());
        }
        return;
    }
    // Give the render app a few frames to actually submit work before claiming
    // the renderer is healthy.
    if *frames >= 3 {
        println!(
            "SMOKE adapter={} backend={:?} device_type={:?}",
            adapter.name, adapter.backend, adapter.device_type
        );
        // Must unwind through Bevy's shutdown: calling process::exit here kills
        // the process mid-frame and the NVIDIA driver thread segfaults (139).
        exit.write(AppExit::Success);
    }
}
