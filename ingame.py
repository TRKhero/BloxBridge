"""Put a Blender model into the game without uploading: its points and colours go in a script
that Rojo syncs, and each player's game builds the mesh with Roblox's EditableMesh."""
import json, re
from pathlib import Path

LIMIT = 190_000  # Studio won't accept a script of 200,000 characters or more
BUILDER = """-- Made by BloxBridge. Builds your Blender models while the game runs, with no upload.
-- It runs on each player's device, so server scripts can't see these parts.
local AssetService = game:GetService("AssetService")
local HttpService = game:GetService("HttpService")
local shared_ = game:GetService("ReplicatedStorage"):WaitForChild("BloxBridge")
local places = require(shared_:WaitForChild("ModelPlaces"))
local models = shared_:WaitForChild("Models")

local function buildPart(info, palette, place, model)
	local mesh = AssetService:CreateEditableMesh()
	assert(mesh, "Roblox wouldn't create the mesh (not enough memory)")
	local colours = {}
	for _, t in info.tris do
		-- new points for every triangle keeps the flat, low-poly look
		local corners = {}
		for i = 1, 3 do
			local v = info.verts[t[i]]
			corners[i] = mesh:AddVertex(Vector3.new(v[1], v[2], v[3]))
		end
		local face = mesh:AddTriangle(corners[1], corners[2], corners[3])
		local id = colours[t[4]]
		if not id then
			local c = palette[t[4]]
			id = mesh:AddColor(Color3.fromRGB(c[1], c[2], c[3]), 1)
			colours[t[4]] = id
		end
		mesh:SetFaceColors(face, { id, id, id })
	end
	local part = AssetService:CreateMeshPartAsync(Content.fromObject(mesh))
	part.Name = info.name
	part.Anchored = true
	part.Color = Color3.new(1, 1, 1)
	part.Material = Enum.Material.SmoothPlastic
	part.Size = part.MeshSize * place.scale
	part.CFrame = CFrame.new(place.position + Vector3.new(info.centre[1], info.centre[2], info.centre[3]) * place.scale)
	part.Parent = model
end

for _, place in places do
	task.spawn(function()
		local ok, why = pcall(function()
			local source = models:WaitForChild(place.model, 10)
			assert(source, "there is no model with that name")
			local data = HttpService:JSONDecode(require(source))
			local model = Instance.new("Model")
			model.Name = place.model
			for _, info in data.parts do
				buildPart(info, data.colours, place, model)
			end
			model.Parent = workspace
		end)
		if not ok then
			warn("BloxBridge couldn't build " .. tostring(place.model) .. ": " .. tostring(why))
		end
	end)
end
"""
NOTE = """3D models made in Blender are data in src/shared/Models. src/client/BloxModels.client.luau builds them on each player's device,
where src/shared/ModelPlaces.luau says. To move or resize one, edit ModelPlaces. Never rewrite the files in Models."""


def module_name(name):
    words = re.findall(r"[A-Za-z0-9]+", name)
    text = "".join(w[:1].upper() + w[1:] for w in words)[:40] or "Model"
    return "Model" + text if text[0].isdigit() else text


def add(project, data_file, name):
    """Write the model, the builder and a place for it. Returns the name used in game."""
    project = Path(project)
    data = json.loads(Path(data_file).read_text("utf-8"))
    text = json.dumps(data, separators=(",", ":"))
    if len(text) > LIMIT:
        raise ValueError("This model is too detailed to put in a script. Ask for a simpler one (about 4,000 triangles "
                         "or fewer), or use Upload to Roblox")
    key = module_name(name)
    folder = project / "src" / "shared" / "Models"
    places = project / "src" / "shared" / "ModelPlaces.luau"
    old = places.read_text("utf-8") if places.exists() else "-- Where each model stands. Change position or scale freely.\nreturn {\n}\n"
    if not re.search(rf'model\s*=\s*"{key}"', old):  # keep a place you have already moved
        end = old.rfind("}")
        if end < 0:
            raise ValueError("ModelPlaces.luau isn't a list any more. Ask the AI to fix it")
        before = old[:end].rstrip()
        code = re.sub(r"--[^\n]*", lambda m: " " * len(m[0]), before).rstrip()  # where the last comment-free text ends
        if not code.endswith(("{", ",", ";")):
            before = before[:len(code)] + "," + before[len(code):]
        spot = len(re.findall(r"\bmodel\s*=", old)) * 15
        old = f'{before}\n\t{{ model = "{key}", position = Vector3.new({spot}, 1, -20), scale = 1 }},\n}}{old[end + 1:]}'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{key}.luau").write_text(f"return [=====[{text}]=====]\n", "utf-8")
    places.write_text(old, "utf-8")
    builder = project / "src" / "client" / "BloxModels.client.luau"
    builder.parent.mkdir(parents=True, exist_ok=True)
    builder.write_text(BUILDER, "utf-8")
    return key
