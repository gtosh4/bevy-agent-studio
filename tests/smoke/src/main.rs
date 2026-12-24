//! Environment smoke test.
//!
//! Proves an environment can build Bevy and bring its renderer up with no
//! display attached, then prints the wgpu adapter it selected. Run it in both
//! modes: `--cpu` must report llvmpipe, `--gpu` must report the real GPU.

use bevy::app::ScheduleRunnerPlugin;
use bevy::prelude::*;
use bevy::render::renderer::RenderAdapterInfo;
use bevy::window::ExitCondition;
use std::time::Duration;

fn main() {
    App::new()
        .add_plugins(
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
        .add_systems(Update, report)
        .run();
}

fn report(
    adapter: Res<RenderAdapterInfo>,
    mut frames: Local<u32>,
    mut exit: MessageWriter<AppExit>,
) {
    *frames += 1;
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
