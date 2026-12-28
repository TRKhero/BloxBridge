-- BloxBridge: sends Play test errors to the BloxBridge app on this PC.
local RunService = game:GetService("RunService")
if not RunService:IsRunning() then return end

local HttpService = game:GetService("HttpService")
local LogService = game:GetService("LogService")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RELAY = "BloxBridgeErrorRelay"

local function watch(send)
	for _, entry in LogService:GetLogHistory() do
		if entry.messageType == Enum.MessageType.MessageError then send(entry.message) end
	end
	LogService.MessageOut:Connect(function(message, kind)
		if kind == Enum.MessageType.MessageError then send(message) end
	end)
end

if RunService:IsServer() then
	local queue = {}
	local function add(text)
		if #queue < 30 then table.insert(queue, text) end
	end
	local function post(body)
		return pcall(function()
			HttpService:RequestAsync({
				Url = "http://127.0.0.1:34873/",
				Method = "POST",
				Headers = { ["Content-Type"] = "application/json", ["X-BloxBridge"] = "1" },
				Body = HttpService:JSONEncode(body),
			})
		end)
	end

	-- Client errors arrive through this, because only the server can send web requests.
	local relay = Instance.new("RemoteEvent")
	relay.Name = RELAY
	relay.Parent = ReplicatedStorage
	relay.OnServerEvent:Connect(function(_, text)
		if type(text) == "string" then add("[client] " .. string.sub(text, 1, 1500)) end
	end)

	post({ reset = true }) -- a new test starts with an empty list
	watch(function(text) add("[server] " .. text) end)
	while true do
		if #queue > 0 then
			local batch = queue
			queue = {}
			post({ messages = batch })
		end
		task.wait(1)
	end
else
	local relay = ReplicatedStorage:WaitForChild(RELAY, 15)
	if relay then
		local sent = 0
		watch(function(text)
			if sent < 30 then
				sent += 1
				relay:FireServer(text)
			end
		end)
	end
end
