#!/usr/bin/env bash
# 在 Ubuntu (WSL2) 内以 root 运行：创建用户、写 /etc/wsl.conf、安装 Docker Engine
set -euo pipefail

USER_NAME="${USER_NAME:-chipdev}"

echo "== 1. 创建用户 $USER_NAME =="
if ! id -u "$USER_NAME" >/dev/null 2>&1; then
  useradd -m -s /bin/bash "$USER_NAME"
fi
# 锁定密码登录：WSL 登录不走密码，sudo 走 NOPASSWD
passwd -l "$USER_NAME" >/dev/null 2>&1 || true
echo "$USER_NAME ALL=(ALL) NOPASSWD:ALL" > "/etc/sudoers.d/90-$USER_NAME"
chmod 0440 "/etc/sudoers.d/90-$USER_NAME"

echo "== 2. 写 /etc/wsl.conf =="
cat > /etc/wsl.conf <<EOF
[user]
default=$USER_NAME

[boot]
systemd=true

[interop]
appendWindowsPath=false
EOF

echo "== 3. 安装 Docker Engine =="
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y ca-certificates curl gnupg
install -m 0755 -d /etc/apt/keyrings

# download.docker.com 在国内时好时坏，优先用阿里云镜像，失败再回退官方源
DOCKER_MIRROR="${DOCKER_MIRROR:-https://mirrors.aliyun.com/docker-ce/linux/ubuntu}"
DOCKER_OFFICIAL="https://download.docker.com/linux/ubuntu"
DOCKER_REPO=""
for candidate in "$DOCKER_MIRROR" "$DOCKER_OFFICIAL"; do
  if curl -fsSL --retry 2 -m 30 "$candidate/gpg" -o /tmp/docker.gpg; then
    DOCKER_REPO="$candidate"
    break
  fi
  echo "  $candidate 不可用，尝试下一个"
done
if [ -z "$DOCKER_REPO" ]; then
  echo "Docker 源均不可用" >&2
  exit 1
fi
echo "  使用 Docker 源: $DOCKER_REPO"
gpg --dearmor --yes -o /etc/apt/keyrings/docker.gpg /tmp/docker.gpg
chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] $DOCKER_REPO $(. /etc/os-release && echo "$VERSION_CODENAME") stable" > /etc/apt/sources.list.d/docker.list
apt-get update -y
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
usermod -aG docker "$USER_NAME"

echo "== 4. 确认 Docker =="
docker --version
if command -v systemctl >/dev/null 2>&1 && systemctl is-system-running >/dev/null 2>&1; then
  systemctl enable --now docker || true
fi

echo "== 02 完成 =="
