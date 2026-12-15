#!/bin/bash
# Установка Resolve Motion на Mac. Запуск:  bash install_mac.sh
set -e
APP_DIR="$(cd "$(dirname "$0")" && pwd)"
HOME_DIR="$HOME/Movies/ResolveMotion"
VENV="$HOME_DIR/.venv"
mkdir -p "$HOME_DIR"

echo "==> Проверяю uv (менеджер Python)"
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

echo "==> Создаю окружение Python 3.12 в $VENV"
uv venv --python 3.12 "$VENV" --allow-existing
echo "==> Ставлю плагин (+ распознавание речи)"
uv pip install --python "$VENV/bin/python" "$APP_DIR[speech,api]" || {
  echo "   Распознавание речи не встало, ставлю без него (можно добавить позже)"
  uv pip install --python "$VENV/bin/python" "$APP_DIR[api]"
}

PY="$VENV/bin/python"

echo "==> Node.js и Remotion (рендер графики)"
NODE_DIR="$HOME_DIR/node"
if command -v node >/dev/null 2>&1 && [ "$(node -p 'process.versions.node.split(".")[0]')" -ge 20 ]; then
  NODE_BIN="$(dirname "$(command -v node)")"
else
  ARCH="$(uname -m)"; [ "$ARCH" = "x86_64" ] && ARCH="x64"
  BASE="https://nodejs.org/dist/latest-v22.x"
  TARBALL="$(curl -fsSL "$BASE/SHASUMS256.txt" | awk '{print $2}' | grep "darwin-$ARCH.tar.gz$")"
  curl -fsSL "$BASE/$TARBALL" -o "/tmp/$TARBALL"
  EXPECTED="$(curl -fsSL "$BASE/SHASUMS256.txt" | grep " $TARBALL$" | awk '{print $1}')"
  ACTUAL="$(shasum -a 256 "/tmp/$TARBALL" | awk '{print $1}')"
  [ "$EXPECTED" = "$ACTUAL" ] || { echo "Контрольная сумма Node.js не совпала, прерываю"; exit 1; }
  rm -rf "$NODE_DIR" && mkdir -p "$NODE_DIR"
  tar -xzf "/tmp/$TARBALL" -C "$NODE_DIR" --strip-components 1
  NODE_BIN="$NODE_DIR/bin"
fi
export PATH="$NODE_BIN:$PATH"
REM_DIR="$HOME_DIR/remotion"
mkdir -p "$REM_DIR"
rsync -a --delete --exclude node_modules --exclude public/cache --exclude public/fonts "$APP_DIR/remotion/" "$REM_DIR/"
(cd "$REM_DIR" && npm install --no-audit --no-fund && npx remotion browser ensure)

echo "==> HyperFrames (GSAP) engine"
HF_DIR="$HOME_DIR/hyperframes"
mkdir -p "$HF_DIR"
rsync -a --exclude node_modules "$APP_DIR/hyperframes/" "$HF_DIR/"
(cd "$HF_DIR" && npm install --no-audit --no-fund && npx hyperframes browser ensure 2>/dev/null || true)
echo "==> Проверяю связь с Resolve (Resolve должен быть открыт)"
"$PY" - <<'PYEOF' || true
from amg import resolve_bridge as rb
try:
    print("   ", rb.status())
except Exception as e:
    print("    Пока не подключилось:", e)
    print("    В Resolve: Preferences > System > General > External scripting using = Local, потом перезапусти Resolve.")
PYEOF

CFG="$HOME/Library/Application Support/Claude/claude_desktop_config.json"
echo "==> Подключаю к Claude Desktop ($CFG)"
mkdir -p "$(dirname "$CFG")"
"$PY" - "$CFG" "$PY" <<'PYEOF'
import json, os, sys, shutil, time
cfg, py = sys.argv[1], sys.argv[2]
data = {}
if os.path.exists(cfg):
    shutil.copy(cfg, cfg + f".bak{int(time.time())}")
    with open(cfg) as fh:
        txt = fh.read().strip()
        data = json.loads(txt) if txt else {}
data.setdefault("mcpServers", {})["resolve-motion"] = {
    "command": py, "args": ["-m", "amg.server"],
    "env": {"AMG_REMOTION_DIR": os.path.expanduser("~/Movies/ResolveMotion/remotion"),
            "AMG_HYPERFRAMES_DIR": os.path.expanduser("~/Movies/ResolveMotion/hyperframes"),
            "PEXELS_API_KEY": os.environ.get("PEXELS_API_KEY", ""),
            "UNSPLASH_ACCESS_KEY": os.environ.get("UNSPLASH_ACCESS_KEY", "")}}
with open(cfg, "w") as fh:
    json.dump(data, fh, indent=2)
print("    готово")
PYEOF

if command -v claude >/dev/null 2>&1; then
  echo "==> Подключаю к Claude Code"
  claude mcp add --scope user resolve-motion -- "$PY" -m amg.server || true
fi
echo "==> Ставлю окно-панель в Resolve (Workspace > Workflow Integrations)"
PLUG_ROOT="/Library/Application Support/Blackmagic Design/DaVinci Resolve/Workflow Integration Plugins"
SAMPLE="/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Workflow Integrations/Examples/SamplePlugin"
STAGE="$HOME_DIR/panel_plugin"
rm -rf "$STAGE" && cp -R "$APP_DIR/resolve_plugin" "$STAGE"
if [ -f "$SAMPLE/manifest.xml" ]; then
  # Use Blackmagic's own sample manifest as the template, with our id/name.
  "$PY" - "$SAMPLE/manifest.xml" "$STAGE/manifest.xml" <<'PYEOF'
import re, sys
src, dst = sys.argv[1], sys.argv[2]
t = open(src, encoding="utf-8").read()
t = re.sub(r"com\.blackmagicdesign\.resolve\.sampleplugin", "com.resolvemotion.panel", t, flags=re.I)
t = re.sub(r"(<Name>)[^<]*(</Name>)", r"\1Resolve Motion\2", t)
t = re.sub(r"(<FilePath>)[^<]*(</FilePath>)", r"\1main.js\2", t)
open(dst, "w", encoding="utf-8").write(t)
PYEOF
fi
echo "   Нужен пароль администратора Mac, чтобы положить панель в папку Resolve:"
sudo mkdir -p "$PLUG_ROOT"
sudo rm -rf "$PLUG_ROOT/com.resolvemotion.panel"
sudo cp -R "$STAGE" "$PLUG_ROOT/com.resolvemotion.panel"

echo
echo "Готово."
echo " - Панель: перезапусти Resolve, потом Workspace > Workflow Integrations > Resolve Motion."
echo " - Для работы через подписку нужен Claude Code: curl -fsSL https://claude.ai/install.sh | bash, потом один раз запусти claude и войди."
echo " - Ещё можно работать из Claude Desktop: перезапусти его, инструменты resolve-motion уже подключены."
