# Ascender

A lift simulator. The build under test is running headless with its agent feature on and serves
the Bevy remote protocol over HTTP on `localhost:15702`.

It opens on a title screen with one button, named `start-button`, labelled "Start". Pressing it
leaves the title screen and shows the shaft view, which draws the car, the shaft and the floor
numbers. The shaft view publishes a `shaft` snapshot section once it is up.

There is no window and no display attached; the game renders into an image.
