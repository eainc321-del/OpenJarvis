# Installing Alfred on Windows

These steps give one person their own private Alfred on their own Windows 10 or 11 PC. For another family member, repeat them on their PC while signed in to their Windows account. Nothing is shared between installs.

## What you need

- Windows 10 or 11, signed in to your own account (no admin rights needed).
- About 6 GB of free space, and an internet connection for the first install.
- A microphone (a laptop's built-in one is fine).
- Optional: an **ElevenLabs API key** for the Butler voice. Without one, Alfred uses a free British voice that runs on your PC.
- Optional: an **Anthropic API key** for smarter answers with Claude. Without one, Alfred uses a free AI model that runs on your PC (slower).

## Install

1. Get **Alfred-Windows.zip** from the person who shared Alfred with you (WhatsApp, email or Google Drive), and save it to your PC.
2. Right-click the zip, choose **Extract All…**, then open the extracted **Alfred** folder.
3. Double-click **Install Alfred.cmd**.
   - If Windows says "Windows protected your PC", click **More info → Run anyway**.
   - The first install takes 10 to 30 minutes. It installs uv and Ollama if you don't have them, then downloads about 2 GB.
   - It asks once for an Anthropic API key. Paste it, or press Enter to skip.
4. When it finishes, Alfred opens in its own window and a round icon appears by the clock. You might need to click the **^** arrow to see it.
5. Type your name when Alfred asks. Then go to **Assistant → Voice**, paste your ElevenLabs key and click **Save key**.

No zip? Download the code from GitHub instead: https://github.com/eainc321-del/OpenJarvis/archive/refs/heads/claude/tender-davinci-3kbs1l.zip. Extract it, then run `scripts\windows\Install Alfred.cmd`. It also installs Node.js and builds the app's screens first, so it takes a little longer.

You can delete the downloaded folder afterwards. The app lives in `%LOCALAPPDATA%\Alfred`, and your settings and chats live in `%USERPROFILE%\.openjarvis`.

## Using it

- **Say "Hey Alfred".** Alfred plays a short chime, opens (or comes to the front), greets you and listens. Speak normally, then pause, and it answers out loud. Press **Esc** or click **End** to stop.
- **The Alfred icon** on the desktop opens Alfred without speaking.
- **The tray icon** (by the clock) shows whether Alfred is listening. Right-click it to **Pause**, **Open Alfred** or **Quit**.
- **Settings:** in **Assistant → Voice**, you can turn "Hey Alfred" off, change how easily it wakes, and set your own greeting.

The first time Alfred hears you, Windows may ask to allow microphone access. Click **Yes**. If it never hears you, open **Settings → Privacy & security → Microphone** and turn on **Let desktop apps access your microphone**.

## If it wakes too often, or not at all

- **It doesn't respond to "Hey Alfred":** in **Assistant → Voice**, move **Wake sensitivity** to the right. Say it clearly, at a normal volume, within a few metres of the microphone.
- **It wakes when nobody called it:** move **Wake sensitivity** to the left.
- **To watch what it hears:** open PowerShell and run the command below, then say "Hey Alfred". A bar shows how sure it is (Ctrl+C to stop).

  ```powershell
  & "$env:LOCALAPPDATA\Alfred\app\.venv\Scripts\python.exe" -m openjarvis.wake --test
  ```

- **Logs** are in `%USERPROFILE%\.openjarvis\logs` (`wake.log` and `server.log`). Send them along if something's wrong.

Alfred only hears you while the PC is on, you are signed in and the screen is unlocked. Listening happens entirely on your PC: nothing is recorded or sent anywhere until you've said "Hey Alfred".

## Updating

Get the newer zip, extract it, and run **Install Alfred.cmd** again. Your settings and chats are kept.

## For the person sharing it

To make a new version to send, run `scripts/windows/make-share-zip.sh` on a committed tree. It builds `dist/Alfred-Windows.zip` (about 20 MB). Send that file over WhatsApp, email or Google Drive.

To share it as a download link instead, open the repository on GitHub, go to **Releases → Draft a new release**, attach the zip, and publish.

## Uninstalling

Double-click **Uninstall Alfred.cmd** in the Alfred folder. It removes the app, the startup entry and the desktop icon, and keeps your settings and chats. To remove those too, run this in PowerShell from the folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall-alfred.ps1 -RemoveData
```

## Options for the installer

Run these from PowerShell inside the Alfred folder's `scripts\windows`.

```powershell
powershell -ExecutionPolicy Bypass -File .\install-alfred.ps1 -NoOllama      # skip the local AI model (use Claude only)
powershell -ExecutionPolicy Bypass -File .\install-alfred.ps1 -NoWakeWord    # no "Hey Alfred" listener
powershell -ExecutionPolicy Bypass -File .\install-alfred.ps1 -Model llama3.2  # a different local model
```
