# macOS-Miscellaneous

面向 Apple Silicon 新 Mac 的配置仓库。使用一个 Bash 入口安装 Homebrew 软件、部署 Bash / Vim 配置和 Bash / zsh 公共 PATH、安装 ble.sh 和 Solarized，并放置 Karabiner 规则。

## 使用

下载或克隆完整仓库后，在原生终端运行。不要用 `sudo bash setup.sh`，也不要仅下载单个脚本；脚本会读取同目录下的配置文件。

```bash
cd macOS-miscellaneous
bash setup.sh --dry-run
# 先编辑并审核 Brewfile，再运行：
bash setup.sh
```

默认交互展示并确认安装清单。已经审核后，可用 `bash setup.sh --yes` 跳过这一次确认。Homebrew 安装、部分 cask、登录 shell 切换仍可能要求管理员密码或系统确认。

首次安装 Homebrew 时，其官方安装器会处理 Command Line Tools；按系统提示完成即可。无需预先安装新版 Bash，脚本可由 macOS 自带的 `/bin/bash` 启动。

清单及需确认的项目见 [Homebrew 审核说明](docs/homebrew-review.md)。`--dry-run` 不联网、不创建备份、不修改文件。

## 自动配置的内容

- 缺少时运行官方 Homebrew 安装器，使用 `/opt/homebrew`；通过 `Brewfile` 安装手动选择的软件，由 Homebrew 解析依赖。
- 安装 Homebrew Bash，注册到 `/etc/shells`，并设为当前用户的登录 shell；可用 `--no-change-shell` 跳过。
- 部署 `~/.bash_profile`、`~/.bashrc` 和当前一致的 `~/.blerc`。保留提示符、`cdf`、zoxide 的 `cd`、Bash 补全和 ble.sh 自动建议；这些交互设置不会影响非交互脚本。
- 根据 Homebrew 元数据，为 `Brewfile` 中已安装的 keg-only formula 生成公共 PATH，覆盖存在的 `opt/<formula>/bin` / `sbin`。Bash 和 zsh 共用，按清单顺序优先于系统命令，重复加载或继承 PATH 都不会重复添加受管理路径。zsh 保留原有配置，仅在 `.zprofile` / `.zshrc` 末尾追加加载行；遵循安装时设置的 `ZDOTDIR`（须位于 HOME 内）。
- 安装与当前构建同一提交的 ble.sh `0.4.0-nightly+d81fd54`（本机源码构建标记为 `devel4+d81fd54`），固定下载文件并校验 SHA-256。
- 部署当前的 Solarized Light dircolors，使用 GNU `gls` 显示文件颜色。安装 iTerm2 动态配置 `Solarized Light (Bash)`，包含 Solarized 调色板和 Bash 登录命令。
- 原样部署当前 `~/.vimrc`，安装固定提交的 vim-plug，并用 `vim -N` 关闭批处理时的 vi 兼容模式，再同步执行 `PlugInstall --sync`，随后检查两个插件的文件是否存在。
- 安装 Karabiner 后，将两个规则文件放入 `~/.config/karabiner/assets/complex_modifications/`。不替换 `karabiner.json` 中已有的设备信息和已启用规则。

脚本不会安装旧的 aria2 / Helix 配置。默认软件清单保留 `ffmpeg-full`，不含标准版 `ffmpeg`、Shottr、mpv 和 MacShot。脚本不会卸载当前机器上的软件。

公共环境保存在 `~/.config/macos-setup/homebrew.sh`，路径清单保存在同目录的 `homebrew-paths`。安装时通过 `brew bundle list --formula` 和 `brew info --json=v2 --formula --installed` 筛选，支持别名和完整 tap 名称；不加入清单外的依赖、未安装的包或不存在的目录，也不使用 `brew link --force`。终端启动不扫描软件清单。修改 Brewfile 或安装状态后重跑安装脚本即可刷新；已安装核心依赖时可加 `--skip-packages`。

重新打开 Bash / zsh 后生效。非交互登录 shell 也会读取公共环境；独立的 `bash -c` / `zsh -c` 通常只继承父进程的 PATH，需要时可显式运行 `source "$HOME/.config/macos-setup/homebrew.sh"`。

### sudo 使用 Touch ID

初始化时会检查 sudo 的 PAM 配置。macOS Sonoma 及更新版本可使用系统更新后仍会保留的 `/etc/pam.d/sudo_local`。在本机终端交互运行、使用系统默认认证栈且当前用户可使用 Touch ID 时，脚本会按需启用，保留密码验证，并在修改已有 `sudo_local` 前备份。首次配置可能需要管理员密码。可以用 `--no-sudo-touch-id` 跳过这一步。[Apple 的 Sonoma 更新说明](https://support.apple.com/en-sg/109030)

Apple Silicon Mac mini 可以配对带 Touch ID 的 Magic Keyboard 并录入指纹。配置后，在本机终端运行 `sudo -k && sudo -v`，清除缓存并重新验证。[Apple 的 Mac mini 键盘指南](https://support.apple.com/guide/mac-mini/magic-keyboard-apd0e7983e19/mac)

### sudo 使用 Apple Watch

要在 Apple Silicon Mac 上使用手表批准 `sudo`，先在系统设置的「登录密码」或「触控 ID 与密码」中开启 Apple Watch 自动解锁。需要 macOS Sonoma 或更新版本，以及 Xcode 或 Command Line Tools。[Apple Watch 自动解锁](https://support.apple.com/en-us/102442)

```bash
bash tools/sudo-watch-id.sh --dry-run
bash tools/sudo-watch-id.sh
```

这个独立入口在普通用户权限下下载、校验并编译固定提交的 `pam-watchid`。首次安装需要 sudo 授权。模块安装在 root 管理的 `/usr/local/lib/pam/macos-setup/`，认证规则写入 `/etc/pam.d/sudo_local`。已有规则按原顺序保留，已有文件先备份。手表不可用或取消确认时，sudo 继续使用系统密码验证。[pam-watchid 上游源码](https://github.com/mostpinkest/pam-watchid/tree/ce04b062ccb70ac781a68c832f9d84bb42816718)

在本机终端运行 `sudo -k && sudo -v` 重新验证。收到手表通知时双击侧边按钮。要验证密码回退，再运行一次并取消手表验证，然后在终端输入 Mac 登录密码。停用时，从 `/etc/pam.d/sudo_local` 删除 `pam_watchid.so.2` 那一行即可。

## 可选软件组：mpv + MacShot

`Brewfile.optional` 保存这一组可选软件及 mpv 主题、统计面板所需字体。普通安装会额外询问一次，默认 `[y/N]` 为跳过。输入 `y` 后一起安装 mpv 和 MacShot，再处理各自的配置。`--yes` 只跳过默认清单确认。非交互运行自动跳过可选组，也可以显式传入 `--skip-optional`。

如果 mpv 正在运行，先退出，然后在完整仓库中运行：

```bash
bash setup.sh --optional-only --dry-run  # 查看可选清单和导入操作
bash setup.sh --optional-only           # 只处理可选组，仍需输入 y
```

这个入口要求已安装 `/opt/homebrew`，不执行 Bash、Vim、Karabiner 或登录 shell 配置。安装使用 `brew bundle install --no-upgrade`，不主动升级已安装项目。已手动放入 Applications、尚未由 Homebrew 管理的同名应用可能产生文件冲突，请先自行处理；脚本不会强制接管或删除它们。`--optional-only --skip-packages` 仍会询问，只为已安装的应用导入配置，不添加 tap、信任或安装软件。

- MacShot 使用 Homebrew 官方 `macshot` cask。模板 [`config/macshot/settings.json`](config/macshot/settings.json) 基于本机 MacShot 4.4.0 的导出，包含强调色、工具栏、`Ctrl+Cmd+A` 区域截图、WebP 格式和其他可迁移偏好。OCR 与二维码捕获使用 `Ctrl+Cmd+T`，避免占用 Chrome 恢复标签页的 `Cmd+Shift+T`。截图目录和屏幕录制权限需要在新机上配置。
- mpv 沿用本机的 `capric98/mpv-app/mpv-app`，由个人维护的 tap 安装 mpv 项目发布的完整 `mpv.app`，不安装 Homebrew `mpv` formula。保存了当前 `mpv.conf`、`input.conf`、两个脚本选项文件、ModernZ v0.3.3 脚本及约 50 KiB 的主题专用图标字体。中文字体由 Homebrew 的 `font-source-han-sans-vf` 安装，ModernZ 与统计面板统一使用 `Source Han Sans SC VF Medium`；统计面板的等宽字体由 `font-fira-code-nerd-font` 提供。仓库不保存思源黑体二进制文件。保留 compact OSC、标题字号，以及无边框、硬件解码、`gpu-next` 和 high-quality 等播放设置。使用 `--skip-packages` 时，需要本机已有上述字体。
- 保留的 mpv 快捷键包括：D / F（含大写）和中英文逗号／句号逐帧后退／前进，Enter 全屏，Space 暂停，上下键调整音量，Tab 切换统计面板。

mpv 导入时逐个备份不同的现有文件，内容相同则跳过，并保留其他文件。若已有其他 OSC 脚本，需自行禁用以免与 ModernZ 同时显示。Homebrew 7 以上仅在用户选择可选组后信任 `capric98/mpv-app/mpv-app`。

首次启动 MacShot 前，脚本把模板转成 `~/Library/Preferences/com.sw33tlie.macshot.macshot.plist`。macOS 在创建 MacShot 的应用容器时会迁移这个文件，整个预置过程可在终端运行。发现已有容器或偏好文件时会跳过。已有用户如果希望用模板替换当前可迁移偏好，可在 **设置 → 通用 → 设置备份 → 导入设置…** 选用同一份 JSON。首次打开应用后，按 macOS 提示授予屏幕录制权限，并检查登录时启动是否已生效。

## 安装后完成几步

1. 重新打开终端。iTerm2 的 **Profiles** 中选择 **Solarized Light (Bash)**；若要以后直接使用，在 Settings > Profiles 中将其设为默认。这样 ANSI dircolors 与终端调色板相互匹配。此脚本未配置 Terminal.app 的颜色。
2. 打开 Karabiner，按 macOS 提示授予输入监控、辅助功能及驱动所需权限，在 **Complex Modifications > Add predefined rule** 中按需启用规则。
3. 左 Shift 单击规则发出 Caps Lock，需要在系统输入法设置中开启 Caps Lock 切换输入源。iTerm2 的全局快捷键规则可能触发 macOS 自动化授权。

规则文件：

| 文件 | 内容 |
| --- | --- |
| `custom_shortcuts.json` | 11 条自定义规则，包含左 Option+E / D / L 和工作区切换；已移除标题和文件名中的个人账号 |
| `windows_shortcuts_on_macos.json` | 30 条 Windows 风格快捷键 |

Windows 风格的三个常用组合键按**键盘位置**使用左 Option（Alt）对应 Win 键，即 Mac 键盘左 Control 旁边的键。标准 PC 键盘上的实体 Win 键通常识别为 Command，两者的键码不同。

MacShot 截图快捷键 `Ctrl+Cmd+A`：已删除旧的 `Shottr: Ctrl+Cmd+A -> Shift+Cmd+2` 规则。`Ctrl+A => Cmd+A (Select all)` 只允许额外的 Caps Lock，避免截走 `Ctrl+Cmd+A`。已有机器可以复制两个更新后的规则文件到 `~/.config/karabiner/assets/complex_modifications/`，在 **Complex Modifications** 中移除旧 Shottr 规则，再移除并重新添加 Ctrl+A 全选规则。Karabiner 在重新添加时才会加载更新后的规则。

| 按键 | 功能 | `custom_shortcuts.json` 中的规则名称 |
| --- | --- | --- |
| `左 Option+E` | 打开 Finder 的个人文件夹 | `Left Option+E => Open Finder (Win+E)` |
| `左 Option+D` | 显示桌面，再按一次恢复窗口 | `Left Option+D => Show Desktop (Win+D)` |
| `左 Option+L` | 锁屏 | `Left Option+L => Lock Screen (Win+L)` |

将更新后的 `custom_shortcuts.json` 复制到 `~/.config/karabiner/assets/complex_modifications/`，在 Karabiner 的 **Complex Modifications > Add predefined rule** 中单独启用这三条。已启用的规则不会随仓库文件自动更新；先移除旧的 `Option + E to open Finder`，再添加新的 E / D / L 规则。无需为此重跑整个安装脚本。

三条规则允许 Caps Lock 开启；带 Shift、Command 或 Control 的组合不匹配，右 Option 不受影响。沿用 Windows 规则中的远程桌面和虚拟机排除列表，让这些应用自行处理快捷键。显示桌面使用 macOS 的 Command–Mission Control，锁屏使用 `Ctrl+Cmd+Q`，见 [Apple 快捷键说明](https://support.apple.com/zh-cn/102650)。

工作区切换：启用 `Ctrl+Left Option+Left/Right => Switch Desktop (Ctrl+Win+Left/Right)`，使用 **Control+左 Option+← / →** 切换上一个／下一个桌面。规则发送 macOS 原生的 `Control+← / →`；需在系统设置 > 键盘 > 键盘快捷键 > 调度中心中启用“向左移动一个空间”和“向右移动一个空间”，并保持其快捷键为 Control+左右方向键。先在调度中心创建多个桌面，或使用全屏应用形成的空间。

工作区规则支持左右 Control、允许 Caps Lock，沿用远程桌面和虚拟机排除列表。已有 Control+左右按词移动规则保持不变；Karabiner 输出的按键不会再次经过这些规则。

已移除标题为 `Ctrl+Tab => Cmd+Tab (Switch application)` 的旧规则；该规则实际匹配 Option+Tab / Option+Shift+Tab，删除后由应用自行处理。

Windows 规则文件中仍保留旧的 `Cmd+L => Logout (CGSession -suspend)`，它与左 Option+L 不同；建议禁用旧规则，避免占用应用原本的 Command+L（如浏览器地址栏）。

Finder 中已移除 `Return => Cmd+o (Open)`、`Delete => Cmd+backspace (Delete)` 和 `Backspace => Cmd+up (Go back)` 三条规则。它们只判断前台应用是否为 Finder，重命名输入时也会触发，例如按 Backspace 会跳到上一级文件夹。Return、Backspace 和 Delete 现在恢复 Finder 原生行为：打开用 `Cmd+O` 或 `Cmd+↓`，返回上一级用 `Cmd+↑`；`F2 => Return (Rename)` 保持不变。

新增 `Shift+Delete => Cmd+backspace (Move to Trash) (Only in Finder)`：在 Finder 中按左右任一 Shift 加向前删除键（Delete），将所选项目移到废纸篓；允许 Caps Lock。Karabiner 发送 `Cmd+Backspace` 时不带 Shift，不会变成清倒废纸篓的 `Shift+Cmd+Backspace`。这条规则同样只判断前台应用，重命名时按 Shift+Delete 也会发送 `Cmd+Backspace`。

将更新后的 `windows_shortcuts_on_macos.json` 复制到 `~/.config/karabiner/assets/complex_modifications/`，在 **Complex Modifications** 中移除上述三条旧规则，再从 **Add predefined rule** 添加 Shift+Delete 规则。

Finder 剪切移动：启用 `Finder: Ctrl+X, Ctrl+V => Cut and paste files (Cmd+C, Cmd+Option+V)`。Finder 不能剪切文件，因此在 Finder 中按 Ctrl+X 会发送 `Cmd+C`，并用变量 `finder_cut_pending` 记下待移动状态；之后在 Finder 中按 Ctrl+V 发送 macOS 原生的 `Cmd+Option+V`，将项目移到当前文件夹并清除状态。没有待移动状态时，Ctrl+V 仍是普通粘贴。在 Finder 中按 Ctrl+C，或在任意应用中按 `Cmd+C` / `Cmd+X`，都会清除状态。规则支持左右 Control、允许 Caps Lock，带其他修饰键的组合交给原有规则。

Karabiner 读不到剪贴板，也不区分是否正在重命名。重命名时按 Ctrl+X 只会复制文字，此时改用 `Cmd+X` / `Cmd+V`。按 Ctrl+X 后若通过右键菜单复制或拖拽，状态不会清除，下一次 Ctrl+V 会移动剪贴板中的原文件；移错时可用 Ctrl+Z 撤销。

将更新后的 `windows_shortcuts_on_macos.json` 复制到 `~/.config/karabiner/assets/complex_modifications/`，从 **Add predefined rule** 添加该规则，并确认它在列表中位于 `Ctrl+C, Ctrl+V, Ctrl+X => Cmd+C (Copy), Cmd+V (Paste), Cmd+X (Cut)` 之前。Karabiner 只执行列表中第一条匹配的规则，见 [官方优先级说明](https://karabiner-elements.pqrs.org/docs/json/complex-modifications-manipulator-evaluation-priority/)。

Chrome 标签页和鼠标操作，以及终端新建标签页（`windows_shortcuts_on_macos.json`）：

| 按键 | 发送给应用的组合 | 功能 |
| --- | --- | --- |
| `Ctrl+T` | `Cmd+T` | 在 Chrome、系统 Terminal 和 iTerm2 中新建标签页 |
| `Ctrl+Shift+T` | `Cmd+Shift+T` | 恢复刚关闭的标签页，可连续恢复 |
| `Ctrl+左键` | `Cmd+左键` | 在后台新标签页打开链接 |
| `Ctrl+Shift+左键` | `Cmd+Shift+左键` | 在新标签页打开链接并切换过去 |

Ctrl+T 在 Chrome（含 Beta、Dev、Canary）、系统 Terminal 和 iTerm2 中生效；Ctrl+Shift+T 仍仅在 Chrome 中生效。鼠标规则限定 Chrome 和 Finder，在 Finder 中保留 Command 点击的多选行为。规则支持左右 Control 和 Caps Lock；Chrome 的标签页规则及点击规则也保留左右 Shift，终端规则不匹配带 Shift 的组合。额外按住 Option 或 Command 时均不匹配。点击规则作用于这些应用中的左键事件，Karabiner 不判断点击位置是否是链接。

将更新后的 `windows_shortcuts_on_macos.json` 复制到 `~/.config/karabiner/assets/complex_modifications/`，在 **Complex Modifications** 中移除已启用的旧 `Ctrl+T => Cmd+T (New tab)` 和 `Ctrl+Left Click => Cmd+Left Click (select multiple items)`（若存在），再从 **Add predefined rule** 添加 `Ctrl+T => Cmd+T (Chrome / Terminal / iTerm2); Ctrl+Shift+T => Cmd+Shift+T (Chrome)` 和 `Chrome / Finder: Ctrl+(Shift)+Left Click => Cmd+(Shift)+Left Click`。替换规则文件不会自动更新已启用规则，无需重跑整个安装脚本。新增的 Ctrl+T 输出不会再次触发全局 `Smart Cmd+T for iTerm2` 规则。

鼠标操作还需在 Karabiner **Devices** 中为实际使用的鼠标开启 **Modify events**；鼠标默认不参与映射，仅启用规则并不足以生效。只开启所用鼠标，不必全局启用所有鼠标。更换鼠标后需为新设备开启；设备标识留在本机，不写入公共规则。Chrome 原生组合见 [Google 快捷键说明](https://support.google.com/chrome/answer/157179?hl=zh-Hans)，鼠标设置见 [Karabiner 官方说明](https://karabiner-elements.pqrs.org/docs/help/how-to/mouse-button/)。

## 备份、重跑与个人信息

不同内容的现有配置会先备份到 `~/.local/state/macos-setup/backups/<时间>-<进程号>/`，按原相对路径保存。内容相同的文件会跳过；重复运行不会追加重复的 shell 配置或规则。安装失败可修复后重跑，已经安装的软件不需要重新安装。备份仅在本机，不放入仓库。

旧 Bash 文件会被备份后替换；需要保留的额外配置请从备份中挑选到 `~/.bashrc.local` / `~/.bash_profile.local`，它们在公共配置之后自动读取。不要直接加载整份旧 `.bashrc`，以免重复初始化 ble.sh。

Vim 安装失败时，详细诊断日志保存在 `~/.local/state/macos-setup/logs/`，权限为仅当前用户可读写。日志不会进入仓库；修复问题后可以重新运行脚本。

Git 和 SSH 的可选公共模板放在 `templates/`，脚本不会覆盖现有 Git / SSH 配置。Git 身份、SSH 密钥、服务器地址、代理认证和令牌只在本机设置：

```bash
git config --global user.name '你的名字'
git config --global user.email '你的邮箱'
git config --global credential.helper osxkeychain
```

有私有路径或代理设置时放入 `~/.bashrc.local`。需要临时在项目中保存私有内容时使用已忽略的 `local/`；`.gitignore` 也忽略原始 `.config/`、`.ssh/`、`.local` 配置及日志。忽略规则不能阻止 `git add -f`，提交前仍要检查 `git diff --cached`。本次整理不会重写旧 Git 历史。

其他选项：

```bash
bash setup.sh --review-packages
bash setup.sh --yes --skip-packages  # 已有 Homebrew 及核心工具时只配置
bash setup.sh --no-change-shell
bash setup.sh --no-sudo-touch-id
bash setup.sh --optional-only          # 以后单独选择安装 mpv + MacShot
bash setup.sh --skip-optional          # 不询问可选组
bash setup.sh --help
```

## 目录

```text
setup.sh                     单一安装入口
Brewfile                     可人工审核的软件清单
Brewfile.optional            单独确认的 mpv + MacShot 和字体清单
config/
  bash/                      Bash 启动文件和 blerc
  shell/                     Bash / zsh 公共 Homebrew 环境
  vim/                       当前 vimrc
  karabiner/complex_modifications/
  dircolors-solarized/        当前 ANSI Light 文件及上游许可证
  iterm2/                    Solarized Light 动态配置及上游许可证
  macshot/                   当前 MacShot 可移植偏好模板
  mpv/                       播放设置、快捷键、ModernZ OSC、图标字体及许可证
templates/                   无个人身份的 Git、SSH 示例
docs/homebrew-review.md       清单来源和审核重点
docs/sources.md               上游来源、固定版本
tests/                       在临时 HOME 中验证脚本行为
tools/homebrew-paths.rb       从 Brewfile 清单与 Homebrew 元数据筛选 keg-only 路径
tools/sudo-touch-id.sh        检查和写入 sudo 的 Touch ID 配置
tools/sudo-watch-id.sh        按需安装 sudo 的 Apple Watch 认证
tools/resize-picture/         原图片处理工具，独立于初始化流程
tools/legacy/                原自定义 aria2 formula，仅归档，不自动安装
```

## 验证与建议

```bash
python3 -m unittest discover -s tests -v
for file in setup.sh tools/sudo-touch-id.sh tools/sudo-watch-id.sh config/bash/bash_profile config/bash/bashrc config/bash/blerc config/shell/homebrew.sh; do
    /bin/bash -n "$file" || break
done
/bin/zsh -n config/shell/homebrew.sh
```

建议将新机流程保持为“软件清单 + 公共配置 + 本机私有覆盖”。密码和 SSH 私钥通过密码管理器或其他可信方式迁移；截图、输入法和 Karabiner 系统权限保留为明确的安装后步骤。额外的 `defaults write` 系统偏好和开机启动项可按需配置。
