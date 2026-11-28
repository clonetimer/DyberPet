# DyberPet

Desktop companions with native sprite animation, character progression, customization, local rooms, and optional local AI.

[简体中文](README.md) | English

**R1 integrated candidate** — [delivery and validation PR #106](https://github.com/clonetimer/DyberPet/pull/106). Until that PR is merged, main does not contain all of R1. This is a CI-tested candidate, not a stable or signed installer.

## Get started

- Windows: use a passing R1 artifact from the [Windows portable workflow](https://github.com/clonetimer/DyberPet/actions/workflows/windows-portable.yml). Extract the complete inner ZIP to a writable folder and launch `DyberPet.exe`. Python is not required for the frozen package.
- Ubuntu 24.04 x86_64 / X11: use a passing R1 artifact from the [Linux portable workflow](https://github.com/clonetimer/DyberPet/actions/workflows/linux-acceptance.yml). Extract the inner tar.gz and launch `./DyberPetDesktop`. System dependencies may be required.

Check the exact commit and availability of the artifact in [PR #106](https://github.com/clonetimer/DyberPet/pull/106). CI artifacts expire. Do not run the application inside an archive.

The [Chinese R1 user guide](docs/r1-user-guide-zh.md) ships with both portable packages. AI is optional; the desktop pet works without a model service.

## Features

- Install your own native role, Codex atlas or GIF/PNG animation through character management. Templates are not bundled character art.
- Customize per-role outfits with explicit preview and calibration.
- Complete focus sessions, earn progression, dispatch exploration and claim collections.
- Use one primary role and up to two lightweight companions; promote a companion to access its full controls.
- Furnish a shared local room, display earned collectibles, and record local partner interactions.
- Connect to a locally running OpenAI-compatible model, opt in to a one-shot screen analysis, or explicitly approve limited desktop actions.

The standalone Live2D engine is not yet integrated into native rooms, wardrobes or companion groups. Visual quality of user-installed art and physical-device, multi-monitor, audio and long-running performance still need local verification. See the [candidate evidence](docs/r1-release-candidate.md) and [personal role import guide](docs/personal_character_install.md).

## Source and development

Use Python 3.11 and the platform-specific requirements file. See [Windows build](docs/windows_portable.md), [Linux acceptance](docs/linux_acceptance.md), [MOD documentation](docs/art_dev.md) and the [frozen previous English README](https://github.com/clonetimer/DyberPet/blob/2dec46700d490c76bd609b90367f2d0f530717c3/README_EN.md).

Based on [ChaozhongLiu/DyberPet](https://github.com/ChaozhongLiu/DyberPet), under [GPL-3.0](LICENSE). Upstream releases are not this fork's R1 artifacts. Third-party character and voice assets retain their own licenses.

## Acknowledgements

- [Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets)
- Demo images partially from [daywa1kr/Desktop-Cat](https://github.com/daywa1kr/Desktop-Cat)
- Animation reference: [yanji255](https://toscode.gitee.com/yanji255/desktop_pet/)
- Dragging and falling reference: [WolfChen1996/DesktopPet](https://github.com/WolfChen1996/DesktopPet)
