Output docs/watch.gif

Set Shell "zsh"
Set FontSize 14
Set Width 1280
Set Height 860
Set Padding 16
Set LineHeight 1.25
Set Theme "Catppuccin Mocha"
Set TypingSpeed 60ms

Hide
Type "export SLSK_HOME=$(mktemp -d) && (uv run python docs/demo/seed.py $SLSK_HOME 60 >/dev/null 2>&1 &) && sleep 2 && clear"
Enter
Sleep 3s
Show

Type "uv run slsk watch"
Sleep 500ms
Enter
Sleep 8s
Type "2"
Sleep 3s
Type "3"
Sleep 3s
Type "4"
Sleep 4s
Type "1"
Sleep 4s
Type "q"
Sleep 1s
