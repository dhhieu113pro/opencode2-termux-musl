# Test opencode2-termux-musl install.sh in a throwaway Termux arm64 container.
# Usage: .\test-install.ps1 [-Version 2.6.3]   (default: latest)
param([string]$Version = 'latest')
docker run --rm --platform linux/arm64 -e OPENCODE_VERSION=$Version termux/termux-docker:aarch64 bash -c 'pkg install -y curl tar python git >/dev/null 2>&1 && git clone -q https://github.com/dhhieu113pro/opencode2-termux-musl ~/o && sh ~/o/install.sh 2>&1 | tail -15 && opencode --version'
