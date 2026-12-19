# EW2790U Controls

Control a **BenQ EW2790U** from Linux over DDC/CI. The desktop app and CLI change
the monitor's own settings, not a software overlay. No Wine, Windows installer,
background service or ddcutil required.

**[Download the x86-64 AppImage](https://github.com/sachingodishela/ew2790u/releases/latest/download/EW2790U-Controls-x86_64.AppImage)** · [Releases and SHA-256 checksums](https://github.com/sachingodishela/ew2790u/releases/latest)

## Run

Built for Ubuntu 24.04 x86-64. Python, GTK 4 and libadwaita are bundled.
Connect one EW2790U, enable DDC/CI in the monitor menu, then run in the download directory:

```sh
chmod +x EW2790U-Controls-x86_64.AppImage
./EW2790U-Controls-x86_64.AppImage
```

If FUSE is unavailable, add `--appimage-extract-and-run`. If the I2C device is
missing, run `sudo modprobe i2c-dev` and refresh. Some docks block DDC/CI;
try a direct cable.

If prompted, **Allow access** uses the host's `pkexec` and `setfacl` to grant your
account read/write access to the detected I2C adapter until it is recreated
(typically at reboot). The app itself runs as your normal user.

## Controls

| Group | Settings |
| --- | --- |
| Picture | Picture mode, brightness, contrast, sharpness, saturation, gamma, color temperature |
| Eye care | Low Blue Light Plus, Brightness Intelligence, sensor sensitivity, light meter |
| Sound | Volume, mute, audio mode |
| Source | USB-C, HDMI 1, HDMI 2, HDMI 3 |

Edit settings and click **Apply**. Apply picture modes separately because they
can change or lock other controls. Switching inputs can disconnect the computer;
use the monitor buttons to switch back if necessary.

## CLI

```sh
./EW2790U-Controls-x86_64.AppImage status
./EW2790U-Controls-x86_64.AppImage brightness +5
./EW2790U-Controls-x86_64.AppImage mode sRGB
./EW2790U-Controls-x86_64.AppImage audio Dialogue
```

Use a control name without a value to see its current setting and choices.
CLI changes apply immediately. Writes are read back except for input switching.

## From source

On Ubuntu 24.04, install `python3-gi`, `gir1.2-gtk-4.0` and `gir1.2-adw-1`, then
run `./ew2790u`. The CLI needs only Python 3.10+ and the standard library.

To build the AppImage on Ubuntu 24.04 x86-64:

```sh
sudo apt install python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 adwaita-icon-theme libglib2.0-bin curl squashfs-tools
python3 -m unittest
python3 packaging/build.py
```

The build reads installed Ubuntu packages and verifies the downloaded AppImage
runtime against a pinned SHA-256. Outputs are in `dist/`. To inspect bundled
dependency notices and Ubuntu source package versions, run the AppImage with
`--appimage-extract` and see `squashfs-root/usr/share/doc/`.

Independent project, not affiliated with or endorsed by BenQ. Designed for the
EW2790U only. The initial release was checked with live reads over USB-C and
simulated writes; firmware and picture mode can affect availability.
