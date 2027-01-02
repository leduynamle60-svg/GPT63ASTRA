import hmac
import os
import re
import threading
import time
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()
_lock = threading.Lock()
_pending: dict[str, Any] | None = None
_studio: dict[str, Any] = {"last_seen": 0, "place_name": "", "selection": [], "last_result": None}
_ALLOWED_MATERIALS = {
    "Plastic", "SmoothPlastic", "Neon", "Wood", "WoodPlanks", "Marble", "Basalt", "Slate",
    "CrackedLava", "Concrete", "Limestone", "Granite", "Pavement", "Brick", "Pebble",
    "Cobblestone", "Rock", "Sandstone", "CorrodedMetal", "DiamondPlate", "Foil", "Metal",
    "Grass", "LeafyGrass", "Sand", "Fabric", "Snow", "Mud", "Ground", "Asphalt", "Salt",
    "Ice", "Glacier", "Glass", "ForceField", "Cardboard", "Carpet", "CeramicTiles",
    "ClayRoofTiles", "RoofShingles", "Leather", "Plaster", "Rubber",
}
_ALLOWED_PROPERTIES = {"Name", "Position", "Size", "Color", "Anchored", "Transparency", "Material"}
_ALLOWED_ROOTS = {"Workspace", "ServerStorage", "ReplicatedStorage", "StarterGui", "StarterPack", "StarterPlayer"}
_ALLOWED_CLASSES = {
    "Model", "Folder", "Part", "WedgePart", "CornerWedgePart", "TrussPart", "Seat", "VehicleSeat",
    "Attachment", "WeldConstraint", "HingeConstraint", "SpringConstraint", "BallSocketConstraint",
    "CylindricalConstraint", "PrismaticConstraint", "RigidConstraint", "AlignPosition", "AlignOrientation",
    "VectorForce", "Torque", "LinearVelocity", "AngularVelocity", "NoCollisionConstraint",
    "RodConstraint", "RopeConstraint", "Motor6D", "Animation",
    "AnimationController", "Animator", "Humanoid", "SpecialMesh",
    "ScreenGui", "Frame", "ScrollingFrame", "TextLabel", "TextButton", "TextBox",
    "UIListLayout", "UIGridLayout", "UIPadding", "UICorner", "UIStroke", "UIAspectRatioConstraint",
    "KeyframeSequence", "Keyframe", "Pose", "Script", "LocalScript", "ModuleScript",
}
# Hiệu ứng: mỗi thuộc tính là (kiểu, nhỏ nhất, lớn nhất)
_EFFECT_PROPERTIES = {
    "ParticleEmitter": {"Enabled": "bool", "Color": "color", "Texture": "asset", "Rate": ("number", 0, 200),
                        "Size": ("number", 0, 10), "LightEmission": ("number", 0, 1),
                        "Lifetime": ("range", 0, 20), "Speed": ("range", -100, 100), "SpreadAngle": ("pair", -180, 180)},
    "PointLight": {"Enabled": "bool", "Color": "color", "Brightness": ("number", 0, 10), "Range": ("number", 0, 60)},
    "Fire": {"Enabled": "bool", "Color": "color", "SecondaryColor": "color",
             "Size": ("number", 2, 30), "Heat": ("number", -25, 25)},
    "Smoke": {"Enabled": "bool", "Color": "color", "Opacity": ("number", 0, 1),
              "RiseVelocity": ("number", -25, 25), "Size": ("number", 0.1, 100)},
    "Sparkles": {"Enabled": "bool", "SparkleColor": "color"},
}
_ALLOWED_CLASSES |= set(_EFFECT_PROPERTIES)
_BASEPART_CLASSES = {"Part", "WedgePart", "CornerWedgePart", "TrussPart", "Seat", "VehicleSeat"}
_GUI_CLASSES = {"ScreenGui", "Frame", "ScrollingFrame", "TextLabel", "TextButton", "TextBox"}
_TEXT_GUI_CLASSES = {"TextLabel", "TextButton", "TextBox"}
_SCRIPT_CLASSES = {"Script", "LocalScript", "ModuleScript"}
_CONSTRAINT_CLASSES = {
    "WeldConstraint", "HingeConstraint", "SpringConstraint", "BallSocketConstraint",
    "CylindricalConstraint", "PrismaticConstraint", "RigidConstraint", "AlignPosition",
    "AlignOrientation", "VectorForce", "Torque", "LinearVelocity", "AngularVelocity",
    "NoCollisionConstraint", "RodConstraint", "RopeConstraint",
}
_TWO_ENDPOINT_CONSTRAINTS = {
    "WeldConstraint": {"Part0", "Part1"}, "Motor6D": {"Part0", "Part1"},
    "HingeConstraint": {"Attachment0", "Attachment1"}, "SpringConstraint": {"Attachment0", "Attachment1"},
    "BallSocketConstraint": {"Attachment0", "Attachment1"}, "CylindricalConstraint": {"Attachment0", "Attachment1"},
    "PrismaticConstraint": {"Attachment0", "Attachment1"}, "RigidConstraint": {"Attachment0", "Attachment1"},
    "AlignPosition": {"Attachment0", "Attachment1"}, "AlignOrientation": {"Attachment0", "Attachment1"},
    "NoCollisionConstraint": {"Part0", "Part1"}, "RodConstraint": {"Attachment0", "Attachment1"},
    "RopeConstraint": {"Attachment0", "Attachment1"},
}
_BOOLEAN_PROPERTIES = {
    "Anchored", "CanCollide", "CanTouch", "CanQuery", "Massless", "Enabled", "Disabled",
    "Visible", "ClipsDescendants", "TextWrapped", "TextScaled", "RichText", "ClearTextOnFocus",
    "TextEditable", "IgnoreGuiInset", "ResetOnSpawn", "UseJumpPower", "AutoRotate", "PlatformStand",
    "LimitsEnabled", "TwistLimitsEnabled", "RigidityEnabled", "ReactionForceEnabled",
    "ReactionTorqueEnabled", "ApplyAtCenterOfMass", "PrimaryAxisOnly",
}
_NUMBER_PROPERTIES = {
    "Transparency", "BackgroundTransparency", "BorderSizePixel", "ZIndex", "Rotation", "ScrollBarThickness",
    "TextSize", "TextTransparency", "DisplayOrder", "MaxSpeed", "Torque", "TurnSpeed", "Time", "Weight",
    "UpperAngle", "LowerAngle", "TwistLowerAngle", "TwistUpperAngle", "AngularVelocity", "MotorMaxTorque",
    "MotorMaxAcceleration", "TargetAngle", "TargetPosition", "ServoMaxTorque", "FreeLength", "Stiffness",
    "Damping", "MinLength", "MaxLength", "Length", "Thickness", "Restitution", "MaxForce", "MaxTorque",
    "Responsiveness", "FillDirectionMaxCells", "AspectRatio", "Health", "MaxHealth", "WalkSpeed", "JumpPower",
    "HipHeight", "Force", "TargetPosition", "MaxAxesForce", "MaxAxesTorque",
}
_STRING_PROPERTIES = {"Text", "PlaceholderText", "DisplayName"}
_REFS_BY_CLASS = {
    "Model": {"PrimaryPart"},
    "WeldConstraint": {"Part0", "Part1"},
    "Motor6D": {"Part0", "Part1"},
    "HingeConstraint": {"Attachment0", "Attachment1"},
    "SpringConstraint": {"Attachment0", "Attachment1"},
    "BallSocketConstraint": {"Attachment0", "Attachment1"},
    "NoCollisionConstraint": {"Part0", "Part1"},
    "RigidConstraint": {"Attachment0", "Attachment1"},
    "CylindricalConstraint": {"Attachment0", "Attachment1"},
    "PrismaticConstraint": {"Attachment0", "Attachment1"},
    "AlignPosition": {"Attachment0", "Attachment1"},
    "AlignOrientation": {"Attachment0", "Attachment1"},
    "VectorForce": {"Attachment0"},
    "Torque": {"Attachment0"},
    "LinearVelocity": {"Attachment0"},
    "AngularVelocity": {"Attachment0"},
    "RodConstraint": {"Attachment0", "Attachment1"},
    "RopeConstraint": {"Attachment0", "Attachment1"},
}
_ENUMS = {
    "Material": _ALLOWED_MATERIALS,
    "Shape": {"Block", "Ball", "Cylinder"},
    "Font": {"Gotham", "GothamBold", "SourceSans", "SourceSansBold", "Arial", "ArialBold"},
    "TextXAlignment": {"Left", "Center", "Right"},
    "TextYAlignment": {"Top", "Center", "Bottom"},
    "ActuatorType": {"None", "Motor", "Servo"},
    "LinearActuatorType": {"None", "Motor", "Servo"},
    "EasingStyle": {"Linear", "Constant", "Elastic", "Cubic", "Bounce", "Sine", "Quad"},
    "EasingDirection": {"In", "Out", "InOut"},
    "RunContext": {"Legacy", "Parallel", "Server", "Client"},
    "MeshType": {"Head", "Sphere", "Cylinder", "Wedge", "Brick", "FileMesh"},
    "TextXAlignment": {"Left", "Center", "Right"},
    "TextYAlignment": {"Top", "Center", "Bottom"},
    "FillDirection": {"Horizontal", "Vertical"},
    "HorizontalAlignment": {"Left", "Center", "Right"},
    "VerticalAlignment": {"Top", "Center", "Bottom"},
    "SortOrder": {"Name", "LayoutOrder"},
    "AutomaticSize": {"None", "X", "Y", "XY"},
    "ZIndexBehavior": {"Sibling", "Global"},
    "ApplyStrokeMode": {"Contextual", "Border"},
    "LineJoinMode": {"Round", "Bevel", "Miter"},
    "RelativeTo": {"Attachment0", "Attachment1", "World"},
    "Mode": {"Line", "Plane"},
    "DominantAxis": {"Width", "Height"},
}


def _validate_effect_property(class_name: str, key: str, value: Any) -> Any:
    rule = _EFFECT_PROPERTIES[class_name].get(key)
    if rule is None:
        raise ValueError(f"{key} is not allowed on {class_name}")

    def is_number(v, low, high):
        return not isinstance(v, bool) and isinstance(v, (int, float)) and low <= v <= high

    if rule == "bool" and isinstance(value, bool):
        return value
    if rule == "color" and isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return value.upper()
    if rule == "asset" and isinstance(value, str) and re.fullmatch(r"rbxassetid://[0-9]{1,20}", value):
        return value
    if isinstance(rule, tuple):
        kind, low, high = rule
        if kind == "number" and is_number(value, low, high):
            return value
        if kind in {"range", "pair"} and isinstance(value, (list, tuple)) and len(value) == 2 \
                and all(is_number(v, low, high) for v in value) and (kind == "pair" or value[0] <= value[1]):
            return [float(v) for v in value]
    raise ValueError(f"Invalid value for {class_name}.{key}")


def _validate_scene_property(class_name: str, key: str, value: Any) -> Any:
    if class_name in _EFFECT_PROPERTIES and key != "Name":
        return _validate_effect_property(class_name, key, value)
    common = {"Name"}
    basepart = {"Size", "Position", "Orientation", "Color", "Material", "Transparency", "Anchored", "CanCollide", "CanTouch", "CanQuery", "Massless", "Shape"}
    gui = {"Size", "Position", "AnchorPoint", "BackgroundColor3", "BackgroundTransparency", "BorderSizePixel", "Visible", "ZIndex", "Rotation", "ClipsDescendants", "AutomaticSize"}
    text_gui = {"Text", "TextColor3", "TextSize", "TextWrapped", "TextScaled", "Font", "TextXAlignment", "TextYAlignment", "TextTransparency", "RichText"}
    constraint = {"Enabled", "LimitsEnabled", "UpperAngle", "LowerAngle", "TwistLimitsEnabled", "TwistLowerAngle", "TwistUpperAngle", "ActuatorType", "LinearActuatorType", "AngularVelocity", "Torque", "MotorMaxTorque", "MotorMaxAcceleration", "TargetAngle", "TargetPosition", "ServoMaxTorque", "FreeLength", "Stiffness", "Damping", "MinLength", "MaxLength", "Length", "Thickness", "Visible", "Restitution", "Force", "MaxForce", "MaxTorque", "Responsiveness", "RigidityEnabled", "ReactionForceEnabled", "ReactionTorqueEnabled", "ApplyAtCenterOfMass", "RelativeTo", "Mode", "WorldPosition", "WorldAxis", "PrimaryAxisOnly", "VectorVelocity", "MaxAxesForce", "MaxAxesTorque"}
    layout_props = {"FillDirection", "HorizontalAlignment", "VerticalAlignment", "SortOrder", "CellSize", "CellPadding", "FillDirectionMaxCells"}
    allowed = common
    if class_name in _BASEPART_CLASSES:
        allowed |= basepart - {"Shape"}
    if class_name == "Part":
        allowed |= {"Shape"}
    if class_name == "VehicleSeat":
        allowed |= {"MaxSpeed", "Torque", "TurnSpeed", "Disabled"}
    if class_name == "Attachment":
        allowed |= {"Position", "Orientation", "Visible"}
    if class_name in _CONSTRAINT_CLASSES or class_name == "Motor6D":
        allowed |= constraint
    if class_name in _GUI_CLASSES - {"ScreenGui"}:
        allowed |= gui
    if class_name in _TEXT_GUI_CLASSES:
        allowed |= text_gui
    if class_name == "TextBox":
        allowed |= {"PlaceholderText", "ClearTextOnFocus", "TextEditable"}
    if class_name == "TextButton":
        allowed |= {"AutoButtonColor", "Modal"}
    if class_name == "ScrollingFrame":
        allowed |= {"CanvasSize", "ScrollBarThickness"}
    if class_name == "UIListLayout":
        allowed |= layout_props - {"CellSize", "CellPadding", "FillDirectionMaxCells"} | {"Padding"}
    if class_name == "UIGridLayout":
        allowed |= layout_props | {"Padding"}
    if class_name == "UIPadding":
        allowed |= {"PaddingLeft", "PaddingRight", "PaddingTop", "PaddingBottom"}
    if class_name == "UICorner":
        allowed |= {"CornerRadius"}
    if class_name == "UIStroke":
        allowed |= {"Thickness", "Transparency", "Color", "Enabled", "ApplyStrokeMode", "LineJoinMode"}
    if class_name == "UIAspectRatioConstraint":
        allowed |= {"AspectRatio", "DominantAxis", "Enabled"}
    if class_name == "ScreenGui":
        allowed |= {"IgnoreGuiInset", "ResetOnSpawn", "DisplayOrder", "Enabled", "ZIndexBehavior"}
    if class_name in _SCRIPT_CLASSES:
        allowed |= {"Source"}
        if class_name in {"Script", "LocalScript"}:
            allowed |= {"Enabled"}
        if class_name == "Script":
            allowed |= {"RunContext"}
    if class_name == "Animation":
        allowed |= {"AnimationId"}
    if class_name == "Humanoid":
        allowed |= {"DisplayName", "Health", "MaxHealth", "WalkSpeed", "JumpPower", "UseJumpPower", "HipHeight", "AutoRotate", "PlatformStand"}
    if class_name == "Keyframe":
        allowed |= {"Time"}
    if class_name == "Pose":
        allowed |= {"Position", "Orientation", "Weight", "EasingStyle", "EasingDirection"}
    if class_name == "SpecialMesh":
        allowed |= {"MeshType", "MeshId", "TextureId", "Scale", "Offset", "VertexColor"}
    if key not in allowed:
        raise ValueError(f"{key} is not allowed on {class_name}")

    if key == "Name":
        if not isinstance(value, str) or not value.strip() or len(value) > 100:
            raise ValueError("Name must be 1-100 characters")
        return value.strip()
    if key in {"Color", "BackgroundColor3", "TextColor3"}:
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError(f"{key} must be a hex color such as #33AAFF")
        return value.upper()
    if key in _ENUMS:
        if not isinstance(value, str) or value not in _ENUMS[key]:
            raise ValueError(f"Unsupported {key} value")
        return value
    is_gui_dimension = key in {"Size", "Position"} and class_name in _GUI_CLASSES - {"ScreenGui"}
    is_canvas_dimension = key == "CanvasSize" and class_name == "ScrollingFrame"
    is_grid_dimension = key in {"CellSize", "CellPadding"} and class_name == "UIGridLayout"
    if is_gui_dimension or is_canvas_dimension or is_grid_dimension:
        if not isinstance(value, (list, tuple)) or len(value) != 4:
            raise ValueError(f"{key} for GUI objects must be [scaleX, offsetX, scaleY, offsetY]")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or abs(v) > 10000 for v in value):
            raise ValueError(f"Invalid GUI {key} values")
        return [float(v) for v in value]
    if key == "AnchorPoint":
        if not isinstance(value, (list, tuple)) or len(value) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1 for v in value):
            raise ValueError("AnchorPoint must be [x, y] between 0 and 1")
        return [float(v) for v in value]
    if key in {"Padding", "PaddingLeft", "PaddingRight", "PaddingTop", "PaddingBottom", "CornerRadius"}:
        if isinstance(value, (list, tuple)) and len(value) == 2 and all(not isinstance(v, bool) and isinstance(v, (int, float)) and abs(v) <= 10000 for v in value):
            return [float(v) for v in value]
        if not isinstance(value, bool) and isinstance(value, (int, float)) and abs(value) <= 10000:
            return float(value)
        raise ValueError(f"{key} must be a pixel number or [scale, offset]")
    if key in {"Scale", "Offset", "VertexColor", "Force", "MaxAxesForce", "MaxAxesTorque", "VectorVelocity", "WorldPosition", "WorldAxis"}:
        return _vector(value, key)
    if key == "Torque" and class_name == "Torque":
        return _vector(value, key)
    if key == "AngularVelocity" and class_name == "AngularVelocity" and isinstance(value, (list, tuple)):
        return _vector(value, key)
    if key in {"MeshId", "TextureId"}:
        if not isinstance(value, str) or not re.fullmatch(r"(?:rbxassetid://[0-9]{1,20})?", value):
            raise ValueError(f"{key} must be an rbxassetid:// URL or empty")
        return value
    if key == "AnimationId":
        if not isinstance(value, str) or not re.fullmatch(r"(?:rbxassetid://[0-9]{1,20})?", value):
            raise ValueError("AnimationId must be an rbxassetid:// URL or empty")
        return value
    if key in {"Position", "Size", "Orientation"}:
        vector = _vector(value, key)
        if key == "Size" and any(v <= 0 or v > 512 for v in vector):
            raise ValueError("Size values must be greater than 0 and at most 512")
        return vector
    if key == "Source":
        if not isinstance(value, str) or len(value) > 20000:
            raise ValueError("Script source must be text no longer than 20,000 characters")
        return value
    if key in _BOOLEAN_PROPERTIES:
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        return value
    if key in _NUMBER_PROPERTIES:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not -100000 <= value <= 100000:
            raise ValueError(f"{key} must be a number in range")
        return value
    if key in _STRING_PROPERTIES:
        if not isinstance(value, str) or len(value) > 500:
            raise ValueError(f"{key} must be text no longer than 500 characters")
        return value
    raise ValueError(f"Invalid value for {class_name}.{key}")


def _validate_build_scene(params: dict[str, Any]) -> dict[str, Any]:
    objects = params.get("objects")
    if not isinstance(objects, list) or not 1 <= len(objects) <= 80:
        raise ValueError("build_scene requires 1-80 objects")
    declared_classes = {
        item.get("id"): item.get("class")
        for item in objects
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    ids = set()
    classes = {}
    clean_objects = []
    for item in objects:
        if not isinstance(item, dict):
            raise ValueError("Each object must be an object definition")
        object_id = item.get("id")
        class_name = item.get("class")
        if not isinstance(object_id, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", object_id) or object_id in ids:
            raise ValueError("Object ids must be unique short identifiers")
        if not isinstance(class_name, str) or class_name not in _ALLOWED_CLASSES:
            raise ValueError(f"Unsupported Roblox class: {class_name}")
        ids.add(object_id)
        classes[object_id] = class_name
        parent = item.get("parent")
        if not isinstance(parent, str) or not parent or len(parent) > 120:
            raise ValueError(f"Object {object_id} needs a parent service or object id")
        if parent == object_id or (parent not in _ALLOWED_ROOTS and parent not in ids):
            raise ValueError(f"Parent {parent} must refer to an earlier object or an allowed service")
        parent_class = classes.get(parent)
        # Model hay đặt mối nối vào Model: chuyển về Part mà nó nối tới.
        if (class_name in _CONSTRAINT_CLASSES or class_name == "Motor6D") and parent_class not in _BASEPART_CLASSES:
            item_refs = item.get("references")
            if isinstance(item_refs, dict):
                target = item_refs.get("Part0") or item_refs.get("Attachment0")
                if isinstance(target, str):
                    if classes.get(target) == "Attachment":
                        target = next((o["parent"] for o in clean_objects if o["id"] == target), None)
                    if classes.get(target) in _BASEPART_CLASSES:
                        parent, parent_class = target, classes[target]
        if class_name in _BASEPART_CLASSES and parent not in {"Workspace"} and parent_class != "Model":
            raise ValueError("BaseParts must be parented to Workspace or a Model")
        if class_name == "Attachment" and parent_class not in _BASEPART_CLASSES:
            raise ValueError("Attachments must be parented to a BasePart")
        if class_name == "Motor6D" and parent_class not in _BASEPART_CLASSES:
            raise ValueError("Motor6D must be parented to a BasePart")
        if class_name in _CONSTRAINT_CLASSES and parent_class not in _BASEPART_CLASSES:
            raise ValueError("Constraints must be parented to a BasePart")
        if class_name in _GUI_CLASSES and parent not in {"StarterGui"} and parent_class not in {"ScreenGui", "Frame", "ScrollingFrame"}:
            raise ValueError("GUI objects must be parented to StarterGui or another GUI container")
        if class_name.startswith("UI") and parent_class not in _GUI_CLASSES:
            raise ValueError("UI layout/style objects must be parented to a GUI object")
        if class_name == "KeyframeSequence" and parent not in {"ServerStorage", "ReplicatedStorage"}:
            raise ValueError("KeyframeSequence drafts must be stored in ServerStorage or ReplicatedStorage")
        if class_name == "Keyframe" and parent_class != "KeyframeSequence":
            raise ValueError("Keyframes must be parented to a KeyframeSequence")
        if class_name == "Pose" and parent_class not in {"Keyframe", "Pose"}:
            raise ValueError("Poses must be parented to a Keyframe or another Pose")
        if class_name == "SpecialMesh" and parent_class not in _BASEPART_CLASSES:
            raise ValueError("SpecialMesh must be parented to a BasePart")
        if class_name in _EFFECT_PROPERTIES and parent_class not in _BASEPART_CLASSES | {"Attachment"}:
            raise ValueError(f"{class_name} must be parented to a BasePart or Attachment")
        if class_name == "Animator" and parent_class not in {"Humanoid", "AnimationController"}:
            raise ValueError("Animator must be parented to a Humanoid or AnimationController")
        if class_name in {"Humanoid", "AnimationController"} and parent_class != "Model":
            raise ValueError(f"{class_name} must be parented to a Model")
        if class_name == "Animation" and parent not in {"ReplicatedStorage"} and parent_class not in {"Animator", "Humanoid", "AnimationController"}:
            raise ValueError("Animation must be parented to ReplicatedStorage or an animation controller")
        props = item.get("properties", {})
        if not isinstance(props, dict) or len(props) > 30:
            raise ValueError(f"Invalid properties for object {object_id}")
        clean_props = {key: _validate_scene_property(class_name, key, value) for key, value in props.items()}
        if class_name in _SCRIPT_CLASSES:
            if parent != "ServerStorage":
                raise ValueError("Generated scripts must be placed directly in ServerStorage for review")
            if class_name in {"Script", "LocalScript"}:
                if clean_props.get("Enabled", False) is True:
                    raise ValueError("Generated scripts must remain disabled")
                clean_props["Enabled"] = False
        refs = item.get("references", {})
        if not isinstance(refs, dict) or set(refs) - _REFS_BY_CLASS.get(class_name, set()):
            raise ValueError(f"Invalid references for {class_name}")
        if any(not isinstance(target, str) for target in refs.values()):
            raise ValueError("Reference targets must be object ids")
        if class_name in _TWO_ENDPOINT_CONSTRAINTS and set(refs) != _TWO_ENDPOINT_CONSTRAINTS[class_name]:
            raise ValueError(f"{class_name} requires both connection references")
        if class_name in {"VectorForce", "Torque", "LinearVelocity", "AngularVelocity"} and set(refs) != {"Attachment0"}:
            raise ValueError(f"{class_name} requires an Attachment0 reference")
        if len(set(refs.values())) != len(refs):
            raise ValueError("Constraint reference targets must be different objects")
        if any(not isinstance(target, str) or target not in declared_classes or target == object_id for target in refs.values()):
            raise ValueError("References must point to a different object id in this build")
        for property_name, target in refs.items():
            expected_class = "Attachment" if property_name.startswith("Attachment") else None
            target_class = declared_classes[target]
            if expected_class and target_class != expected_class:
                raise ValueError(f"{property_name} must reference an Attachment")
            if not expected_class and (not isinstance(target_class, str) or target_class not in _BASEPART_CLASSES):
                raise ValueError(f"{property_name} must reference a BasePart")
        clean_objects.append({"id": object_id, "class": class_name, "parent": parent,
                              "properties": clean_props, "references": refs})
    return {"objects": clean_objects}


class Heartbeat(BaseModel):
    place_name: str = Field(default="", max_length=120)
    selection: list[dict[str, Any]] = Field(default_factory=list, max_length=25)


class CommandResult(BaseModel):
    command_id: str = Field(max_length=64)
    status: str = Field(max_length=20)
    message: str = Field(default="", max_length=500)


def _authorize(authorization: str | None) -> None:
    expected = os.getenv("ROBLOX_BRIDGE_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Roblox bridge token is not configured")
    supplied = authorization or ""
    if not hmac.compare_digest(supplied, f"Bearer {expected}"):
        raise HTTPException(status_code=401, detail="Invalid bridge token")


def _vector(value: Any, label: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{label} must contain three numbers")
    result = []
    for number in value:
        if isinstance(number, bool) or not isinstance(number, (int, float)) or not -2048 <= number <= 2048:
            raise ValueError(f"{label} values must be between -2048 and 2048")
        result.append(float(number))
    return result


def _properties(values: Any) -> dict[str, Any]:
    if not isinstance(values, dict) or not values or set(values) - _ALLOWED_PROPERTIES:
        raise ValueError("Only the allowed Part properties can be changed")
    result = {}
    for key, value in values.items():
        if key == "Name":
            if not isinstance(value, str) or not value.strip() or len(value) > 100:
                raise ValueError("Name must be 1-100 characters")
            result[key] = value.strip()
        elif key in {"Position", "Size"}:
            result[key] = _vector(value, key)
            if key == "Size" and any(number <= 0 or number > 512 for number in result[key]):
                raise ValueError("Size values must be greater than 0 and at most 512")
        elif key == "Color":
            if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                raise ValueError("Color must be a hex color such as #33AAFF")
            result[key] = value.upper()
        elif key == "Anchored":
            if not isinstance(value, bool):
                raise ValueError("Anchored must be true or false")
            result[key] = value
        elif key == "Transparency":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise ValueError("Transparency must be between 0 and 1")
            result[key] = float(value)
        elif key == "Material":
            if not isinstance(value, str) or value not in _ALLOWED_MATERIALS:
                raise ValueError("Material is not in the supported material list")
            result[key] = value
    return result


def validate_action(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict) and "studio_action" in raw:
        raw = raw["studio_action"]
    if not isinstance(raw, dict):
        raise ValueError("Expected a studio_action object")
    action = raw.get("action")
    params = raw.get("parameters", {})
    if not isinstance(params, dict):
        raise ValueError("parameters must be an object")

    if action == "create_part":
        name = params.get("name", "Part")
        if not isinstance(name, str) or not name.strip() or len(name) > 100:
            raise ValueError("Part name must be 1-100 characters")
        size = _vector(params.get("size", [4, 1, 4]), "size")
        if any(number <= 0 or number > 512 for number in size):
            raise ValueError("Size values must be greater than 0 and at most 512")
        position = _vector(params.get("position", [0, 5, 0]), "position")
        color = params.get("color", "#4F8CFF")
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("Color must be a hex color such as #33AAFF")
        anchored = params.get("anchored", True)
        if not isinstance(anchored, bool):
            raise ValueError("anchored must be true or false")
        material = params.get("material", "SmoothPlastic")
        if not isinstance(material, str) or material not in _ALLOWED_MATERIALS:
            raise ValueError("Material is not in the supported material list")
        clean_params = {
            "name": name.strip(), "size": size, "position": position,
            "color": color.upper(), "anchored": anchored, "material": material,
        }
    elif action == "modify_selected":
        clean_params = {"properties": _properties(params.get("properties"))}
    elif action == "build_scene":
        clean_params = _validate_build_scene(params)
    else:
        raise ValueError("Supported actions are create_part and modify_selected")

    summary = raw.get("summary", "")
    if not isinstance(summary, str):
        summary = ""
    return {
        "id": str(uuid4()),
        "action": action,
        "summary": summary[:240],
        "parameters": clean_params,
    }


def enqueue_action(raw: Any) -> tuple[bool, str]:
    global _pending
    try:
        command = validate_action(raw)
    except ValueError as exc:
        return False, str(exc)
    with _lock:
        if time.time() - _studio["last_seen"] > 30:
            return False, "Roblox Studio chưa kết nối. Mở plugin và kết nối trước nhé."
        if _pending is not None:
            return False, "Đang có một lệnh chờ xác nhận trong Roblox Studio. Hãy xử lý lệnh đó trước."
        _pending = command
    return True, command["summary"] or command["action"]


def studio_context() -> str:
    with _lock:
        if time.time() - _studio["last_seen"] > 30:
            return "Roblox Studio đang ngoại tuyến."
        return (
            f"Roblox Studio đang kết nối. Place: {_studio['place_name'] or 'không rõ'}. "
            f"Selection (JSON): {_studio['selection']}. "
            f"Kết quả lệnh gần nhất: {_studio['last_result'] or 'chưa có'}."
        )[:6000]


@router.post("/studio/heartbeat")
def heartbeat(payload: Heartbeat, authorization: str | None = Header(default=None)):
    _authorize(authorization)
    selection = []
    for item in payload.selection[:25]:
        if not isinstance(item, dict):
            continue
        selection.append({
            "name": str(item.get("name", ""))[:100],
            "class": str(item.get("class", ""))[:80],
            "path": str(item.get("path", ""))[:300],
            "properties": item.get("properties", {}) if isinstance(item.get("properties"), dict) else {},
        })
    with _lock:
        _studio.update(last_seen=time.time(), place_name=payload.place_name[:120], selection=selection)
    return {"ok": True}


@router.get("/studio/poll")
def poll(authorization: str | None = Header(default=None)):
    _authorize(authorization)
    with _lock:
        return {"command": _pending}


@router.post("/studio/result")
def result(payload: CommandResult, authorization: str | None = Header(default=None)):
    global _pending
    _authorize(authorization)
    if payload.status not in {"applied", "rejected", "error"}:
        raise HTTPException(status_code=422, detail="Unknown result status")
    with _lock:
        if _pending is None or _pending["id"] != payload.command_id:
            raise HTTPException(status_code=404, detail="Pending command not found")
        _studio["last_result"] = {"status": payload.status, "message": payload.message}
        _pending = None
    return {"ok": True}