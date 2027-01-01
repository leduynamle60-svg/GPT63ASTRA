# Chat AI + Roblox Studio Bridge

The web chat can read the current Roblox Studio selection and propose a multi-object build. The Studio plugin shows the JSON plan and waits for **Apply** or **Reject**. Supported classes include Models, primitive Parts and VehicleSeats, Attachments, common constraints/joints, basic GUI trees, SpecialMesh assets, Animation/Animator instances, and KeyframeSequence drafts. Builds are limited to 80 allowlisted objects and validated properties/references.

Generated Script and LocalScript drafts are placed directly in ServerStorage with `Enabled = false`, then opened in the Script Editor for review. ModuleScripts are also stored in ServerStorage. They are never enabled or moved into a running service by the plugin. Review generated code yourself before moving or enabling it. Animation keyframes are drafts; publishing an animation asset and testing it on the target rig still require manual Studio steps. A VehicleSeat and wheel constraints may need additional tuning or a reviewed control script before the vehicle is drivable.

## Render setup

Deploy this repository as a Render Web Service using `render.yaml`. Set these secrets in the Render dashboard under **Environment**:

- `FOSTA_API_KEY`: API key for the configured FOSTA-compatible Responses API.
- `CHAT_PASSWORD`: password for the web chat login.
- `ROBLOX_BRIDGE_TOKEN`: a long, random token shared with the Studio plugin. Keep it private.

`CHAT_USERNAME` defaults to `admin`; `FOSTA_BASE_URL` is already set in `render.yaml`. The service refuses to start on Render if `CHAT_PASSWORD` is missing. Redeploy after saving environment changes.

## Persistent chat history

Conversations are stored in SQLite and scoped to the authenticated username. Locally, the database defaults to `du_lieu/chat_history.sqlite3`. To keep it across Render deploys/restarts, attach a persistent disk to the web service with mount path `/var/data`, then set `CHAT_DB_PATH` to `/var/data/chat_history.sqlite3` in the service environment and redeploy. Render persistent disks may require a paid service plan. Without a mounted persistent disk, Render's local filesystem is ephemeral and history can disappear when the instance is replaced.

The old browser-only Gradio chat history is not automatically imported; conversations started with the new sidebar are stored server-side. User text and scaled image attachments are stored with each conversation so later turns can reuse them as context.

## Install the Studio plugin

1. Copy the latest `RobloxStudioPlugin.lua` from this repository into Roblox Studio's local `Plugins` folder. On Windows this is usually `%LOCALAPPDATA%\Roblox\Plugins`. Replace any older copy, ensure the filename ends in `.lua` (not `.lua.txt`), then restart Studio.
2. In Render, copy the deployed service URL (for example `https://your-service.onrender.com`). Do not include a path after the hostname.
3. In Studio, open **Plugins > Chat AI > ChatBridge**. Enter the HTTPS app URL and the exact `ROBLOX_BRIDGE_TOKEN` value from Render, then connect.
4. Log in to the web chat with the configured username and password. Ask it to build a scene, vehicle mockup, GUI, or animation draft.
5. Review the scrollable build plan in the Studio plugin. Click **Apply proposal** to create the objects or **Reject proposal** to discard it.

The plugin sends the selected instances' names, paths, and basic Part properties to the chat service while connected. The bridge only accepts authenticated plugin requests. Disconnect the plugin when it is not in use.

## Local run

Install `requirements.txt`, set `FOSTA_API_KEY`, then run `python app.py` and open `http://127.0.0.1:7860`. For local Studio testing, also set `ROBLOX_BRIDGE_TOKEN`; the web login is optional when `PORT` is not set.
