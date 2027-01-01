# Chat AI + Roblox Studio Bridge

The web chat can read the current Roblox Studio selection and propose creating or modifying Parts. The Studio plugin shows the exact proposed values and waits for **Apply** or **Reject**; it never runs generated Luau code. Supported changes are limited to creating a Part or changing allowlisted properties on selected BaseParts.

## Render setup

Deploy this repository as a Render Web Service using `render.yaml`. Set these secrets in the Render dashboard under **Environment**:

- `FOSTA_API_KEY`: API key for the configured FOSTA-compatible Responses API.
- `CHAT_PASSWORD`: password for the web chat login.
- `ROBLOX_BRIDGE_TOKEN`: a long, random token shared with the Studio plugin. Keep it private.

`CHAT_USERNAME` defaults to `admin`; `FOSTA_BASE_URL` is already set in `render.yaml`. The service refuses to start on Render if `CHAT_PASSWORD` is missing. Redeploy after saving environment changes.

## Install the Studio plugin

1. Copy `RobloxStudioPlugin.lua` into Roblox Studio's local `Plugins` folder. On Windows this is usually `%LOCALAPPDATA%\Roblox\Plugins`. Create the folder if needed, save the file there, then restart Studio.
2. In Render, copy the deployed service URL (for example `https://your-service.onrender.com`). Do not include a path after the hostname.
3. In Studio, open **Plugins > Chat AI > ChatBridge**. Enter the HTTPS app URL and the exact `ROBLOX_BRIDGE_TOKEN` value from Render, then connect.
4. Log in to the web chat with the configured username and password. Ask it to inspect the selection, create a Part, or change selected Parts.
5. Review the proposal and its displayed parameters in the Studio plugin. Click **Apply proposal** to perform it or **Reject proposal** to discard it.

The plugin sends the selected instances' names, paths, and basic Part properties to the chat service while connected. The bridge only accepts authenticated plugin requests. Disconnect the plugin when it is not in use.

## Local run

Install `requirements.txt`, set `FOSTA_API_KEY`, then run `python app.py` and open `http://127.0.0.1:7860`. For local Studio testing, also set `ROBLOX_BRIDGE_TOKEN`; the web login is optional when `PORT` is not set.
