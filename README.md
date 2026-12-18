# ЧУГУННЫЙ УНИТАЗ Linux (CU-OS)

**CU-OS: If it bugs you, flush it.**

An experimental Arch Linux live ISO project, built with Archiso through GitHub Actions. The first milestone is a bootable x86_64 live image with the Archiso base environment and XFCE packages.

## Build

1. Open **Actions**.
2. Select **Build CU-OS ISO**.
3. Choose **Run workflow** on `main`.
4. Download the `CU-OS-0.1.0-x86_64` artifact after the workflow succeeds.

The build runs in an Arch Linux container and uses the official Archiso releng profile as its foundation.

## Important status

This is an early prototype. XFCE and LightDM are included in the image, but desktop auto-login and first-boot polish are not yet configured. The `flush` command is currently a safe demo command set, not a real package manager. It does not delete files or modify the system.

The ISO targets x86_64 PCs and virtual machines. UTM SE compatibility and performance on iPad need testing.
