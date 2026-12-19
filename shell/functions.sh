vgm() {
  local files=($(git ls-files --modified --others --exclude-standard))
  if [ ${#files[@]} -eq 0 ]; then
    echo "No modified or untracked files."
  else
    vim -p "${files[@]}"
  fi
}

codex-personal() {
  local profile="$HOME/Documents/AlexAxthelm/codex-personal"
  mkdir -p "$profile/codex-home" "$profile/user-data"

  open -n -a "/Applications/ChatGPT.app" \
    --env "CODEX_HOME=$profile/codex-home" \
    --env "CODEX_ELECTRON_USER_DATA_PATH=$profile/user-data" \
    --args --user-data-dir="$profile/user-data"
}
