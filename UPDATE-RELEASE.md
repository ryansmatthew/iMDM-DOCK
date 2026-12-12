# Signed GitHub updates

The desktop updater accepts only public stable GitHub Releases from
`ryansmatthew/iMDM-DOCK`. Each release must contain exactly the updater assets
below, in addition to any optional files:

- `iMDM-Dock-X.Y.Z-win-x64.msi`
- `update-manifest.json`
- `update-manifest.sig`

The app verifies the Ed25519 signature over the manifest, then verifies the MSI
size and SHA-256 hash before it offers installation. It never downloads or
installs an update without the user selecting the corresponding buttons.

## First updater-enabled release

The installed 2.1.3 MSI cannot acquire this feature retroactively. Build a
tested, source-compatible newer MSI with the same Windows Installer UpgradeCode,
then have users install that one bootstrap release manually. Only subsequent
releases can be installed from inside the app.

Do not build that bootstrap from the recovered 2.0.3 source while the 2.1.3
source recovery is incomplete: doing so can remove behavior present in 2.1.3.

## Publishing a release

Keep the Ed25519 private key outside this repository. Back it up securely; loss
of that key means a new app release with a replacement embedded public key is
required. Never upload the private key to GitHub or include it in a release.

After building and testing a real MSI, run:

```powershell
& .\tools\publish_github_update.py `
  --msi D:\path\to\iMDM-Dock-X.Y.Z-win-x64.msi `
  --private-key D:\secure\location\imdm-dock-update-ed25519.pem `
  --notes-file .\release-notes.md
```

The command uses `gh release create`; authenticate GitHub CLI first. Add
`--dry-run` to print the command and validate the inputs without publishing.
The tag must be `vX.Y.Z`, must be newer than the application version, and must
be a public stable release (not draft or prerelease).

Before publishing, also verify the installer upgrade path on a non-production
Windows machine. Authenticode-signing the MSI remains recommended in addition to
the updater manifest signature.
