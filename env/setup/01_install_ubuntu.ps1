# 重启后以管理员身份运行：安装 WSL2 Ubuntu 24.04、创建开发用户、安装 Docker Engine，并可选运行 ORFS 冒烟验证
# 用法：powershell -ExecutionPolicy Bypass -File 01_install_ubuntu.ps1 [-Location <path>] [-SkipOrfs]
# 仿真栈（Python + cocotb + Verilator）另见 06_install_sim_stack.sh 与 07_verify_sim_stack.sh
param(
  [string]$Location = (Join-Path $env:LOCALAPPDATA 'wsl'),
  [switch]$SkipOrfs
)

$ErrorActionPreference = 'Stop'
$distro = 'Ubuntu-24.04'
$loc    = $Location
$here   = Split-Path -Parent $MyInvocation.MyCommand.Path

function To-WslPath([string]$winPath) {
  $drive = $winPath.Substring(0, 1).ToLower()
  return "/mnt/$drive" + ($winPath.Substring(2) -replace '\\', '/')
}

Write-Output '== 1. 检查 WSL 是否可用 =='
& wsl.exe --status
if ($LASTEXITCODE -ne 0) { throw "WSL 不可用（exit=$LASTEXITCODE）。请确认已启用 WSL 与 VirtualMachinePlatform 功能并完成重启" }

Write-Output '== 2. 安装 Ubuntu 24.04（不启动交互式建用户向导）=='
$list = (& wsl.exe --list --quiet 2>$null | Out-String)
if (($list -replace '\s', '') -notmatch $distro) {
  New-Item -ItemType Directory -Force -Path $loc | Out-Null
  & wsl.exe --install -d $distro --no-launch --location $loc
  if ($LASTEXITCODE -ne 0) {
    Write-Output '带 --location 安装失败，改用默认位置重试'
    & wsl.exe --install -d $distro --no-launch
    if ($LASTEXITCODE -ne 0) { throw "安装 $distro 失败（exit=$LASTEXITCODE）" }
  }
} else {
  Write-Output "$distro 已安装，跳过"
}

Write-Output '== 3. 以 root 初始化并执行 02_setup_ubuntu.sh（建用户 + 装 Docker）=='
& wsl.exe -d $distro -u root -- bash (To-WslPath (Join-Path $here '02_setup_ubuntu.sh'))
if ($LASTEXITCODE -ne 0) { throw "02_setup_ubuntu.sh 失败（exit=$LASTEXITCODE）" }

Write-Output '== 4. 重启发行版，使 /etc/wsl.conf 默认用户与 systemd 生效 =='
& wsl.exe --terminate $distro
Start-Sleep -Seconds 3

& wsl.exe -d $distro -- bash -lc 'echo "user=$(whoami)"; docker --version'

if (-not $SkipOrfs) {
  Write-Output '== 5. 验证 Docker 并运行 ORFS ASAP7 冒烟测试（03_verify_orfs.sh）=='
  & wsl.exe -d $distro -- bash (To-WslPath (Join-Path $here '03_verify_orfs.sh'))
  if ($LASTEXITCODE -ne 0) { throw "03_verify_orfs.sh 失败（exit=$LASTEXITCODE）" }
}

Write-Output '== 全部完成 =='
