local HttpService = game:GetService("HttpService")
local Selection = game:GetService("Selection")
local ScriptEditorService = game:GetService("ScriptEditorService")
local ChangeHistoryService = game:GetService("ChangeHistoryService")

local toolbar = plugin:CreateToolbar("Chat AI")
local toggleButton = toolbar:CreateButton("ChatBridge", "Connect Chat AI to Roblox Studio", "")
toggleButton.ClickableWhenViewportHidden = true

local widgetInfo = DockWidgetPluginGuiInfo.new(
    Enum.InitialDockState.Float,
    true,
    false,
    380,
    680,
    320,
    600
)
local widget = plugin:CreateDockWidgetPluginGui("ChatAIStudioBridge", widgetInfo)
widget.Title = "Chat AI Studio Bridge"

local baseUrl = plugin:GetSetting("ChatAIStudioBridgeUrl") or "https://YOUR-APP.onrender.com"
local token = ""
local running = false
local pendingCommand = nil
local LAST_COMMAND_ID = "ChatAIStudioLastCommandId"
local PROCESSING_COMMAND_ID = "ChatAIStudioProcessingCommandId"
local LAST_RESULT_STATUS = "ChatAIStudioLastResultStatus"
local LAST_RESULT_MESSAGE = "ChatAIStudioLastResultMessage"

local root = Instance.new("Frame")
root.Size = UDim2.fromScale(1, 1)
root.BackgroundColor3 = Color3.fromRGB(20, 25, 39)
root.BorderSizePixel = 0
root.Parent = widget

local layout = Instance.new("UIListLayout")
layout.Padding = UDim.new(0, 9)
layout.SortOrder = Enum.SortOrder.LayoutOrder
layout.Parent = root

local padding = Instance.new("UIPadding")
padding.PaddingTop = UDim.new(0, 14)
padding.PaddingBottom = UDim.new(0, 14)
padding.PaddingLeft = UDim.new(0, 14)
padding.PaddingRight = UDim.new(0, 14)
padding.Parent = root

local function addLabel(text, height)
    local label = Instance.new("TextLabel")
    label.Size = UDim2.new(1, 0, 0, height or 28)
    label.BackgroundTransparency = 1
    label.Font = Enum.Font.Gotham
    label.TextSize = 14
    label.TextColor3 = Color3.fromRGB(224, 230, 245)
    label.TextXAlignment = Enum.TextXAlignment.Left
    label.TextWrapped = true
    label.Text = text
    label.Parent = root
    return label
end

local function addInput(placeholder, initial)
    local box = Instance.new("TextBox")
    box.Size = UDim2.new(1, 0, 0, 38)
    box.BackgroundColor3 = Color3.fromRGB(35, 43, 62)
    box.BorderSizePixel = 0
    box.ClearTextOnFocus = false
    box.Font = Enum.Font.Gotham
    box.TextSize = 13
    box.TextColor3 = Color3.fromRGB(245, 247, 252)
    box.PlaceholderColor3 = Color3.fromRGB(151, 162, 187)
    box.PlaceholderText = placeholder
    box.Text = initial or ""
    box.TextXAlignment = Enum.TextXAlignment.Left
    box.Parent = root
    local innerPadding = Instance.new("UIPadding")
    innerPadding.PaddingLeft = UDim.new(0, 10)
    innerPadding.PaddingRight = UDim.new(0, 10)
    innerPadding.Parent = box
    return box
end

local function addButton(text, color)
    local button = Instance.new("TextButton")
    button.Size = UDim2.new(1, 0, 0, 38)
    button.BackgroundColor3 = color
    button.BorderSizePixel = 0
    button.Font = Enum.Font.GothamSemibold
    button.TextSize = 14
    button.TextColor3 = Color3.fromRGB(255, 255, 255)
    button.Text = text
    button.Parent = root
    return button
end

addLabel("Chat AI / Roblox Studio", 30).Font = Enum.Font.GothamBold
addLabel("App URL")
local urlInput = addInput("https://your-app.onrender.com", baseUrl)
addLabel("Bridge token (lưu trong bộ nhớ plugin đến khi đóng Studio)")
local tokenInput = addInput("Dán ROBLOX_BRIDGE_TOKEN", "")
local connectButton = addButton("Connect", Color3.fromRGB(72, 111, 226))
local statusLabel = addLabel("Chưa kết nối", 36)
local selectionLabel = addLabel("Selection: 0 objects", 26)
addLabel("Tác vụ hợp lệ sẽ tự áp dụng. Script draft vẫn luôn bị tắt.", 36)
local commandLabel = Instance.new("TextBox")
commandLabel.Size = UDim2.new(1, 0, 0, 150)
commandLabel.BackgroundColor3 = Color3.fromRGB(27, 34, 51)
commandLabel.BorderSizePixel = 0
commandLabel.ClearTextOnFocus = false
commandLabel.Font = Enum.Font.Code
commandLabel.TextSize = 12
commandLabel.TextColor3 = Color3.fromRGB(224, 230, 245)
commandLabel.TextXAlignment = Enum.TextXAlignment.Left
commandLabel.TextYAlignment = Enum.TextYAlignment.Top
commandLabel.TextWrapped = true
commandLabel.MultiLine = true
commandLabel.TextEditable = false
commandLabel.Text = "Chưa nhận lệnh nào."
commandLabel.Parent = root

local function request(path, method, body)
    local headers = { Authorization = "Bearer " .. token }
    if body then
        headers["Content-Type"] = "application/json"
    end
    local response = HttpService:RequestAsync({
        Url = baseUrl .. path,
        Method = method,
        Headers = headers,
        Body = body and HttpService:JSONEncode(body) or nil,
    })
    if not response.Success then
        error("HTTP " .. tostring(response.StatusCode) .. ": " .. response.Body)
    end
    if response.Body == "" then
        return {}
    end
    return HttpService:JSONDecode(response.Body)
end

local function colorHex(color)
    return string.format("#%02X%02X%02X", math.floor(color.R * 255 + 0.5), math.floor(color.G * 255 + 0.5), math.floor(color.B * 255 + 0.5))
end

local function vectorArray(vector)
    return { vector.X, vector.Y, vector.Z }
end

local function selectedObjects()
    local result = {}
    for _, instance in ipairs(Selection:Get()) do
        if #result >= 25 then
            break
        end
        local item = {
            name = instance.Name,
            class = instance.ClassName,
            path = instance:GetFullName(),
            properties = {},
        }
        if instance:IsA("BasePart") then
            item.properties = {
                Position = vectorArray(instance.Position),
                Size = vectorArray(instance.Size),
                Color = colorHex(instance.Color),
                Anchored = instance.Anchored,
                Material = instance.Material.Name,
                Transparency = instance.Transparency,
                Orientation = vectorArray(instance.Orientation),
                Shape = instance:IsA("Part") and instance.Shape.Name or nil,
            }
        end
        table.insert(result, item)
    end
    return result
end

local function sendResult(command, resultStatus, message)
    request("/studio/result", "POST", {
        command_id = command.id,
        status = resultStatus,
        message = message,
    })
    pendingCommand = nil
    commandLabel.Text = message
end

local function toVector(value)
    return Vector3.new(value[1], value[2], value[3])
end

local function toColor(value)
    local hex = string.gsub(value, "#", "")
    local number = tonumber(hex, 16)
    return Color3.fromRGB(bit32.rshift(number, 16), bit32.band(bit32.rshift(number, 8), 255), bit32.band(number, 255))
end

local function focusInstance(instance)
    local camera = workspace.CurrentCamera
    if not camera or not instance then
        return false
    end
    if instance:IsA("Model") then
        local boundsCFrame, boundsSize = instance:GetBoundingBox()
        camera:ZoomToExtents(boundsCFrame, boundsSize)
        return true
    end
    if instance:IsA("BasePart") then
        camera:ZoomToExtents(instance.CFrame, instance.Size)
        return true
    end
    local part = instance:FindFirstChildWhichIsA("BasePart", true)
    if part then
        camera:ZoomToExtents(part.CFrame, part.Size)
        return true
    end
    return false
end

local function applyCommand(command)
    local params = command.parameters
    if command.action == "create_part" then
        local part = Instance.new("Part")
        part.Name = params.name
        part.Size = toVector(params.size)
        part.Position = toVector(params.position)
        part.Color = toColor(params.color)
        part.Anchored = params.anchored
        part.Material = Enum.Material[params.material] or Enum.Material.SmoothPlastic
        part.Parent = workspace
        Selection:Set({ part })
        focusInstance(part)
        return "Created " .. part.Name
    end

    if command.action == "modify_selected" then
        local properties = params.properties
        local changed = 0
        for _, instance in ipairs(Selection:Get()) do
            if instance:IsA("BasePart") then
                for property, value in pairs(properties) do
                    if property == "Position" or property == "Size" then
                        instance[property] = toVector(value)
                    elseif property == "Color" then
                        instance.Color = toColor(value)
                    elseif property == "Material" then
                        instance.Material = Enum.Material[value]
                    else
                        instance[property] = value
                    end
                end
                changed += 1
            end
        end
        if changed == 0 then
            error("Select at least one BasePart before applying this change")
        end
        return "Updated " .. tostring(changed) .. " selected Part(s)"
    end

    if command.action == "build_scene" then
        local objects = command.parameters.objects
        local instances = {}
        local created = {}
        local rootInstances = {}
        local scriptSources = {}
        local enumProperties = {
            Material = "Material", Shape = "PartType", Font = "Font",
            TextXAlignment = "TextXAlignment", TextYAlignment = "TextYAlignment",
            ActuatorType = "ActuatorType", LinearActuatorType = "LinearActuatorType",
            EasingStyle = "EasingStyle", EasingDirection = "EasingDirection", RunContext = "RunContext",
            FillDirection = "FillDirection", HorizontalAlignment = "HorizontalAlignment",
            VerticalAlignment = "VerticalAlignment", SortOrder = "SortOrder",
            AutomaticSize = "AutomaticSize", ZIndexBehavior = "ZIndexBehavior",
            ApplyStrokeMode = "ApplyStrokeMode", LineJoinMode = "LineJoinMode",
            RelativeTo = "ActuatorRelativeTo", Mode = "VelocityConstraintMode",
            MeshType = "MeshType",
        }
        local vectorProperties = { Size = true, Position = true, Orientation = true }
        local extraVectorProperties = {
            Scale = true, Offset = true, VertexColor = true, Force = true,
            MaxAxesForce = true, MaxAxesTorque = true, VectorVelocity = true,
            WorldPosition = true, WorldAxis = true,
        }
        local udim2Properties = { CanvasSize = true, CellSize = true, CellPadding = true }
        local udimProperties = {
            Padding = true, PaddingLeft = true, PaddingRight = true,
            PaddingTop = true, PaddingBottom = true, CornerRadius = true,
        }
        local roots = {
            Workspace = workspace,
            ServerStorage = game:GetService("ServerStorage"),
            ReplicatedStorage = game:GetService("ReplicatedStorage"),
            StarterGui = game:GetService("StarterGui"),
            StarterPack = game:GetService("StarterPack"),
            StarterPlayer = game:GetService("StarterPlayer"),
        }

        local function convertValue(className, property, value)
            if className == "ParticleEmitter" then
                if property == "Color" then return ColorSequence.new(toColor(value)) end
                if property == "Size" then return NumberSequence.new(value) end
                if property == "Lifetime" or property == "Speed" then return NumberRange.new(value[1], value[2]) end
                if property == "SpreadAngle" then return Vector2.new(value[1], value[2]) end
                return value
            end
            if property == "SecondaryColor" or property == "SparkleColor" then
                return toColor(value)
            end
            if (className == "Fire" or className == "Smoke") and property == "Size" then
                return value
            end
            if property == "Color" or property == "BackgroundColor3" or property == "TextColor3" then
                return toColor(value)
            end
            if property == "AnchorPoint" then
                return Vector2.new(value[1], value[2])
            end
            if vectorProperties[property] or extraVectorProperties[property]
                or (property == "AngularVelocity" and type(value) == "table") then
                if className == "Pose" and (property == "Position" or property == "Orientation") then
                    return value
                end
                if ({ ScreenGui = true, Frame = true, ScrollingFrame = true, TextLabel = true, TextButton = true, TextBox = true })[className] and (property == "Size" or property == "Position") then
                    return UDim2.new(value[1], value[2], value[3], value[4])
                end
                return toVector(value)
            end
            if udim2Properties[property] then
                return UDim2.new(value[1], value[2], value[3], value[4])
            end
            if udimProperties[property] then
                if type(value) == "table" then
                    return UDim.new(value[1], value[2])
                end
                return UDim.new(0, value)
            end
            if enumProperties[property] then
                return Enum[enumProperties[property]][value]
            end
            return value
        end

        local ok, err = pcall(function()
            for _, definition in ipairs(objects) do
                local instance = Instance.new(definition.class)
                instances[definition.id] = instance
                table.insert(created, instance)
                if definition.class == "Script" or definition.class == "LocalScript" then
                    instance.Enabled = false
                end
                local posePosition, poseOrientation
                for property, value in pairs(definition.properties) do
                    if definition.class == "Pose" and property == "Position" then
                        posePosition = value
                    elseif definition.class == "Pose" and property == "Orientation" then
                        poseOrientation = value
                    elseif property == "Source" then
                        scriptSources[instance] = value
                    else
                        instance[property] = convertValue(definition.class, property, value)
                    end
                end
                if definition.class == "Pose" and (posePosition or poseOrientation) then
                    local position = posePosition or { 0, 0, 0 }
                    local orientation = poseOrientation or { 0, 0, 0 }
                    instance.CFrame = CFrame.new(position[1], position[2], position[3])
                        * CFrame.fromOrientation(math.rad(orientation[1]), math.rad(orientation[2]), math.rad(orientation[3]))
                end
            end

            for _, definition in ipairs(objects) do
                local instance = instances[definition.id]
                if roots[definition.parent] then
                    if definition.parent == "Workspace" then
                        table.insert(rootInstances, instance)
                    end
                else
                    instance.Parent = instances[definition.parent]
                end
            end

            for _, definition in ipairs(objects) do
                if roots[definition.parent] then
                    instances[definition.id].Parent = roots[definition.parent]
                end
            end

            for _, definition in ipairs(objects) do
                local instance = instances[definition.id]
                for property, targetId in pairs(definition.references) do
                    instance[property] = instances[targetId]
                end
            end

            for scriptInstance, source in pairs(scriptSources) do
                ScriptEditorService:UpdateSourceAsync(scriptInstance, function()
                    return source
                end)
                local opened, openError = ScriptEditorService:OpenScriptDocumentAsync(scriptInstance)
                if not opened then
                    error("Could not open script draft for review: " .. tostring(openError))
                end
            end
        end)

        if not ok then
            for index = #created, 1, -1 do
                pcall(function() created[index]:Destroy() end)
            end
            error("Build failed; partial instances were removed: " .. tostring(err))
        end

        if #rootInstances > 0 then
            Selection:Set(rootInstances)
            focusInstance(rootInstances[1])
        end
        return "Created " .. tostring(#objects) .. " Studio objects"
    end
    error("Unsupported action")
end

local function reportCommandResult(command, resultStatus, message)
    local ok, err = pcall(sendResult, command, resultStatus, message)
    if not ok then
        pendingCommand = command
        statusLabel.Text = "Đã xử lý lệnh; đang thử gửi trạng thái lại."
        commandLabel.Text = "Không chạy lại để tránh tạo trùng. Bridge báo lỗi: " .. tostring(err)
        return false
    end
    statusLabel.Text = resultStatus == "applied" and "Đã tự áp dụng lệnh." or "Lệnh lỗi; xem thông báo bên dưới."
    return true
end

local function handleCommand(command)
    if pendingCommand and pendingCommand.id == command.id then
        reportCommandResult(
            command,
            plugin:GetSetting(LAST_RESULT_STATUS) or "error",
            plugin:GetSetting(LAST_RESULT_MESSAGE) or "Đang thử gửi kết quả lại."
        )
        return
    end

    local lastCommandId = plugin:GetSetting(LAST_COMMAND_ID)
    if lastCommandId == command.id then
        reportCommandResult(
            command,
            plugin:GetSetting(LAST_RESULT_STATUS) or "applied",
            plugin:GetSetting(LAST_RESULT_MESSAGE) or "Đã xử lý trước đó; chỉ gửi lại xác nhận."
        )
        return
    end

    if plugin:GetSetting(PROCESSING_COMMAND_ID) == command.id then
        local message = "Plugin bị ngắt giữa lúc dựng. Hãy kiểm tra Workspace trước khi gửi lại lệnh."
        plugin:SetSetting(LAST_COMMAND_ID, command.id)
        plugin:SetSetting(LAST_RESULT_STATUS, "error")
        plugin:SetSetting(LAST_RESULT_MESSAGE, message)
        plugin:SetSetting(PROCESSING_COMMAND_ID, nil)
        reportCommandResult(command, "error", message)
        return
    end

    pendingCommand = command
    local summary = command.summary ~= "" and command.summary or command.action
    commandLabel.Text = "Đang tự áp dụng: " .. summary .. "\n\n" .. HttpService:JSONEncode(command.parameters)
    statusLabel.Text = "Đang dựng trong Roblox Studio..."
    plugin:SetSetting(PROCESSING_COMMAND_ID, command.id)
    pcall(function()
        ChangeHistoryService:SetWaypoint("Before Chat AI action")
    end)
    local ok, message = pcall(applyCommand, command)
    local resultStatus = ok and "applied" or "error"
    message = tostring(message)
    if ok then
        pcall(function()
            ChangeHistoryService:SetWaypoint("After Chat AI action")
        end)
    end
    plugin:SetSetting(LAST_COMMAND_ID, command.id)
    plugin:SetSetting(LAST_RESULT_STATUS, resultStatus)
    plugin:SetSetting(LAST_RESULT_MESSAGE, string.sub(message, 1, 500))
    plugin:SetSetting(PROCESSING_COMMAND_ID, nil)
    if not ok then
        statusLabel.Text = "Lỗi khi tự áp dụng."
    end
    reportCommandResult(command, resultStatus, message)
end

connectButton.MouseButton1Click:Connect(function()
    if running then
        running = false
        token = ""
        pendingCommand = nil
        connectButton.Text = "Connect"
        statusLabel.Text = "Đã ngắt kết nối."
        return
    end
    baseUrl = string.gsub(urlInput.Text, "/+$", "")
    token = tokenInput.Text
    if not string.match(baseUrl, "^https://") or token == "" then
        statusLabel.Text = "Nhập app URL HTTPS và bridge token trước."
        token = ""
        return
    end
    plugin:SetSetting("ChatAIStudioBridgeUrl", baseUrl)
    tokenInput.Text = ""
    running = true
    connectButton.Text = "Disconnect"
    statusLabel.Text = "Đang kết nối..."

    task.spawn(function()
        while running do
            local ok, err = pcall(function()
                local selection = selectedObjects()
                selectionLabel.Text = "Selection: " .. tostring(#selection) .. " objects"
                request("/studio/heartbeat", "POST", {
                    place_name = game.Name,
                    selection = selection,
                })
                local response = request("/studio/poll", "GET")
                statusLabel.Text = "Đã kết nối với Chat AI."
                local command = response.command
                if command then
                    handleCommand(command)
                elseif not command and not pendingCommand then
                    commandLabel.Text = "Chưa nhận lệnh nào."
                end
            end)
            if not ok then
                statusLabel.Text = "Bridge lỗi: " .. tostring(err)
            end
            task.wait(8)
        end
    end)
end)

toggleButton.Click:Connect(function()
    widget.Enabled = not widget.Enabled
end)