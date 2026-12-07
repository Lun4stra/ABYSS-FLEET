# ABYSS FLEET 0.7.0 - Windows + VPS builder

This repository is prepared to compile the Windows game and Linux dedicated server from the ABYSS FLEET 0.7.0 source archive.

## Build the game

1. Download `ABYSS-FLEET-0.7.0-Source.zip` from the ChatGPT conversation.
2. On this repository page choose **Add file > Upload files**, upload the ZIP **to the repository root**, and click **Commit changes**. Keep the filename exactly `ABYSS-FLEET-0.7.0-Source.zip`.
3. That commit automatically starts the build workflow. Go to **Actions > Build ABYSS FLEET 0.7.0 (Windows + Linux)**.
4. Open the successful run and download both artifacts under **Artifacts**:
   - `ABYSS-FLEET-Windows-x64` - contains the Windows executable.
   - `ABYSS-FLEET-Server-Linux-x64` - contains the Linux dedicated server.

The workflow reads the ZIP and extracts its enclosed `ABYSS-FLEET-Source/` directory, then compiles Rust on the platform-specific GitHub-hosted runners.

**Important:** this repository is public; do not upload API keys, passwords, private configuration, or saved player data. The build is not successful until the workflow jobs finish with green checks. No Android APK is produced.

If the jobs fail, open the relevant job log on the Actions page. The underlying source archive can be fixed and re-uploaded, then the workflow will run again.
