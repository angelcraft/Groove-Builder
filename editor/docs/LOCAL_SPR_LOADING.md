# Local SPR resources

The Stage pose inspector stores a validated SPR and decoded PNG together
in IndexedDB. Import both files once using the file picker. The editor
restores that pair on the same browser profile and origin when Stage mounts.
The files are copied into device-local browser storage. Changes to the
source folder require reimporting the pair. Use Forget local SPR resources
to delete this saved pair. Browser data clearing removes it as well.

This storage does not upload the files or put them in a runtime package.
Keep original resources outside public, src/assets and the repository.

The current raster origin is provisional. Part alignment is still awaiting
the native transform and hierarchy evidence requested from Grokki in PR #10
comment 7281714984. Cue synchronization remains an explicit calibration.
The pose inspector does not establish faithful SceneRing rendering.
