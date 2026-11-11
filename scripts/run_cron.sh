#!/bin/bash
# Cron wrapper script for AI Research Curator
# Handles environment setup and logging

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${SCRIPT_DIR}/logs"
mkdir -p "${LOG_DIR}"

LOG_FILE="${LOG_DIR}/cron_$(date +%Y%m%d).log"

echo "=== AI Research Curator - $(date) ===" >> "${LOG_FILE}"

# Load .env if exists (includes CLAUDE_BIN_DIR, API keys, etc.)
if [ -f "${SCRIPT_DIR}/.env" ]; then
    set -a
    source "${SCRIPT_DIR}/.env"
    set +a
fi

# Add Claude CLI path to PATH (saved by setup.sh during installation)
if [ -n "${CLAUDE_BIN_DIR}" ] && [ -d "${CLAUDE_BIN_DIR}" ]; then
    export PATH="${CLAUDE_BIN_DIR}:${PATH}"
    echo "[PATH] Claude CLI: ${CLAUDE_BIN_DIR}/claude" >> "${LOG_FILE}"
else
    echo "[PATH] CLAUDE_BIN_DIR not set, Claude CLI may not be available" >> "${LOG_FILE}"
fi

# Update code from GitHub.
#
# Two files belong to this machine, everything else follows GitHub exactly:
#   config/config.yaml       - this user's journals, keywords, Slack on/off
#   data/paper_history.json  - papers already sent (dedup)
# (.env and data/papers/ are gitignored and never touched.)
#
# The old stash + `git pull --ff-only` approach failed every single week from
# 2026-08 to 2026-11: a modified requirements.txt and two modules that existed
# here untracked before upstream added them both blocked the fast-forward, and
# the stash-pop conflict rule kept upstream's config over the user's. So:
# save the two user files, hard-reset the tree to origin, put them back.
cd "${SCRIPT_DIR}"
echo "[Update] checking GitHub for updates..." >> "${LOG_FILE}"
OLD_HEAD=$(git rev-parse HEAD 2>/dev/null)
BRANCH=$(git rev-parse --abbrev-ref HEAD 2>/dev/null)
[ -z "${BRANCH}" ] || [ "${BRANCH}" = "HEAD" ] && BRANCH=main
USER_FILES="config/config.yaml data/paper_history.json"
if git fetch origin "${BRANCH}" >> "${LOG_FILE}" 2>&1; then
    TARGET=$(git rev-parse "origin/${BRANCH}")
    if [ "${OLD_HEAD}" != "${TARGET}" ]; then
        KEEP_DIR=$(mktemp -d)
        for f in ${USER_FILES}; do
            if [ -f "${f}" ]; then
                mkdir -p "${KEEP_DIR}/$(dirname "${f}")"
                cp -p "${f}" "${KEEP_DIR}/${f}"
            fi
        done
        # reset --hard also replaces untracked files that upstream now tracks.
        if git reset --hard "${TARGET}" >> "${LOG_FILE}" 2>&1; then
            echo "[Update] updated ${OLD_HEAD:0:7} -> ${TARGET:0:7}" >> "${LOG_FILE}"
        else
            echo "[Update] reset failed, using current version" >> "${LOG_FILE}"
        fi
        for f in ${USER_FILES}; do
            [ -f "${KEEP_DIR}/${f}" ] && cp -p "${KEEP_DIR}/${f}" "${f}"
        done
        rm -rf "${KEEP_DIR}"
    else
        echo "[Update] already up to date (${OLD_HEAD:0:7})" >> "${LOG_FILE}"
    fi
else
    echo "[Update] git fetch failed (offline?), using current version" >> "${LOG_FILE}"
fi

# Save new commits since previous run for changelog display in HTML report
NEW_HEAD=$(git rev-parse HEAD 2>/dev/null)
mkdir -p "${SCRIPT_DIR}/data"
PENDING_FILE="${SCRIPT_DIR}/data/pending_changelog.txt"
if [ -n "${OLD_HEAD}" ] && [ "${OLD_HEAD}" != "${NEW_HEAD}" ]; then
    git log --pretty=format:"%h|%s" "${OLD_HEAD}..${NEW_HEAD}" > "${PENDING_FILE}" 2>/dev/null
    NEW_COMMITS=$(wc -l < "${PENDING_FILE}")
    echo "[Update] ${NEW_COMMITS} new commits saved to changelog" >> "${LOG_FILE}"
fi

# Setup venv if not exists, then activate
VENV_DIR="${SCRIPT_DIR}/venv"
if [ ! -d "${VENV_DIR}" ]; then
    echo "[Setup] Creating venv..." >> "${LOG_FILE}"
    python3 -m venv "${VENV_DIR}" >> "${LOG_FILE}" 2>&1
fi
source "${VENV_DIR}/bin/activate"

# Update dependencies if requirements changed
pip install -r requirements.txt -q >> "${LOG_FILE}" 2>&1

# Run the pipeline
python3 -m src.main --config config/config.yaml >> "${LOG_FILE}" 2>&1

echo "=== Completed: $(date) ===" >> "${LOG_FILE}"
echo "" >> "${LOG_FILE}"
