#!/bin/bash
set -e

SOURCE_DIR="$(chezmoi source-path)"
LOG="$HOME/.local/share/chezmoi/sync.log"

cd "$SOURCE_DIR"

chezmoi re-add 2>>"$LOG"

# 先全部暂存，再扫描暂存树的完整内容（不打印密钥本身）
git add -A

if ! git diff --cached --quiet 2>/dev/null; then
    # 如确认安全可用 DOTFILES_SYNC_ALLOW_KEYS=1 强制放行
    if [ -z "${DOTFILES_SYNC_ALLOW_KEYS:-}" ]; then
        SCANNER="$HOME/.local/bin/dotfiles-secret-scan"
        if [ ! -x "$SCANNER" ]; then
            echo "找不到机密扫描器 $SCANNER，已中止同步" >&2
            git reset -q
            exit 1
        fi
        if ! SCAN_OUT=$("$SCANNER" 2>&1); then
            printf '%s\n' "$SCAN_OUT" >&2
            printf '%s\n' "$SCAN_OUT" >>"$LOG"
            echo "本次变更未提交、未推送" >&2
            git reset -q
            exit 1
        fi
    fi

    git commit -m "auto: $(date +%F-%T)" >>"$LOG" 2>&1
    git push origin master >>"$LOG" 2>&1
fi
