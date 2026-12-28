"""Lossless review bundles and a bounded native DEXPI 2.0.1 process projection."""

from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
from importlib.resources import files
import json

from lxml import etree

from .matching import RESEARCH_RULE_VERSION, RULE_VERSION, _pair, continuation_edge, reconstruct
from .review import DEXPI_PROFILE, ReviewSession, _review_state, review_context
from .schema import (
    ContractError, EVIDENCE_GRAPH_FLOOR_VERSION, UTILITY_FLOOR_REASON, UTILITY_SCALE, VERSION,
    content_hash, digest, fingerprint, json_bytes, validate_bundle, validate_contract,
)

_XML_LIMIT = 32 * 1024 * 1024
_GRAPHML = "http://graphml.graphdrawing.org/xmlns"
_CORE_URI = "https://data.dexpi.org/models/2.0.1/Core.xml"
_PLANT_URI = "https://data.dexpi.org/models/2.0.1/Plant.xml"
_IMPORTS = {"Core": _CORE_URI, "Plant": _PLANT_URI}
_RESOURCES = {
    "DEXPI_XML_Schema.xsd": "0bd6568b7c52fd59ac4ef6d8547ab2b2aa890c009a3a1bfbc5d7cc18c53b36e6",
    "Builtin.xml": "75bb247a5f1ddcd12e5df74b6acf6877496b8962d1332ec4184e0aaabdfa485e",
    "Core.xml": "7136f8440c08c8bf7759c4e9eb614b046cc3196f2f45695122629a2020e61e4a",
    "Plant.xml": "0a5175535c1263464fee653c7b99f38eb810c15824f84155748eac165f50edbf",
}
_ENG = "Core/EngineeringModel"
_PLANT = "Plant/PlantModel"
_SYSTEM = "Plant/Piping.PipingNetworkSystem"
_SEGMENT = "Plant/Piping.PipingNetworkSegment"
_PIPE = "Plant/Piping.Pipe"
_PORT = "Plant/Piping.PipingNode"
_IN = "Plant/Piping.FlowInPipeOffPageConnector"
_OUT = "Plant/Piping.FlowOutPipeOffPageConnector"
_MATE = "Plant/Piping.PipeOffPageConnectorObjectReference"
_NOZZLE = "Plant/ProcessEquipment.ProcessNozzle"
_TEE = "Plant/Piping.PipeTee"
_GATE = "Plant/Piping.GateValve"
_TANK = "Plant/ProcessEquipment.Tank"
_PUMP = "Plant/ProcessEquipment.CentrifugalPump"
_SUPPORTED_EXPLICIT = {"TANK": _TANK, "CENTRIFUGAL-PUMP": _PUMP, "GATE-VALVE": _GATE, "TEE": _TEE}
_TAG_PROPERTY = {
    _TANK: "TagName", _PUMP: "TagName", _GATE: "PipingComponentName", _TEE: "PipingComponentName",
    _IN: "PipeConnectorNumber", _OUT: "PipeConnectorNumber",
}
_PROFILE = {
    _ENG: {"ConceptualModel", "ExportDateTime", "OriginatingSystemName",
           "OriginatingSystemVendorName", "OriginatingSystemVersion"},
    _PLANT: {"TaggedPlantItems", "PipingNetworkSystems"},
    _SYSTEM: {"Segments"},
    _SEGMENT: {"Items", "Connections"},
    _PIPE: {"SourceItem", "TargetItem", "SourceNode", "TargetNode"},
    _PORT: set(),
    _IN: {"Nodes", "ConnectorReference", "PipeConnectorNumber"},
    _OUT: {"Nodes", "ConnectorReference", "PipeConnectorNumber"},
    _MATE: {"ReferencedConnector"},
    _NOZZLE: {"Nodes"},
    _TEE: {"Nodes", "PipingComponentName"},
    _GATE: {"Nodes", "PipingComponentName"},
    _TANK: {"Nozzles", "TagName"},
    _PUMP: {"Nozzles", "TagName"},
}


def _xml(data: bytes):
    if not isinstance(data, bytes) or len(data) > _XML_LIMIT:
        raise ContractError("xml-size", "Expected XML bytes no larger than 32 MiB")
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, recover=False, huge_tree=False,
        remove_comments=True, remove_pis=True,
    )
    try:
        root = etree.fromstring(data, parser=parser)
    except etree.XMLSyntaxError as exc:
        raise ContractError("xml-syntax", "XML is not a well-formed bounded document") from exc
    if root.getroottree().docinfo.doctype:
        raise ContractError("xml-dtd", "Instance XML cannot declare a DTD or entity")
    return root


def _json_object(data: str | None):
    def reject_duplicate(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("duplicate JSON field")
        return result

    try:
        value = json.loads(data, object_pairs_hook=reject_duplicate)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ContractError("graphml-json", "Review GraphML requires valid unique-key JSON fields") from exc
    if not isinstance(value, dict):
        raise ContractError("graphml-json", "Review GraphML data must be a JSON object")
    return value


def export_json(bundle: dict) -> bytes:
    """Serialize the review graph and mark trust for independent verification on import."""
    return json_bytes(validate_bundle(bundle)) + b"\n"


def _graph_tag(name):
    return f"{{{_GRAPHML}}}{name}"


def _graph_data(element, key, value):
    etree.SubElement(element, _graph_tag("data"), key=key).text = json_bytes(value).decode("utf-8")


def export_graphml(bundle: dict) -> bytes:
    """Export a directed multigraph with graph, node and relation records intact."""
    graph = validate_bundle(bundle)
    encoded = etree.Element(_graph_tag("graphml"), nsmap={None: _GRAPHML})
    for scope, key in (("graph", "bundle"), ("node", "pipinggraph_node"), ("edge", "pipinggraph_edge")):
        etree.SubElement(encoded, _graph_tag("key"), {"id": key, "for": scope, "attr.name": key, "attr.type": "string"})
    view = etree.SubElement(encoded, _graph_tag("graph"), id="review", edgedefault="directed")
    _graph_data(view, "bundle", {key: row for key, row in graph.items() if key not in ("nodes", "edges")})
    for node in graph["nodes"]:
        item = etree.SubElement(view, _graph_tag("node"), id=node["id"])
        _graph_data(item, "pipinggraph_node", node)
    for edge in graph["edges"]:
        item = etree.SubElement(view, _graph_tag("edge"), id=edge["id"], source=edge["source"], target=edge["target"])
        _graph_data(item, "pipinggraph_edge", edge)
    data = etree.tostring(encoded, encoding="UTF-8", xml_declaration=True)
    if len(data) > _XML_LIMIT:
        raise ContractError("xml-size", "GraphML serialization exceeds 32 MiB")
    return data


def _extract_graph_data(parent, key):
    children = parent.findall(_graph_tag("data"))
    if len(children) != 1 or children[0].get("key") != key or len(children[0]):
        raise ContractError("graphml-profile", f"Expected exactly one {key} record")
    if key != "bundle" and len(parent) != 1:
        raise ContractError("graphml-profile", "Review nodes and edges cannot contain nested graph content")
    return _json_object(children[0].text)


def import_graphml(data: bytes) -> dict:
    """Read the lossless review profile, checking XML and JSON endpoint agreement."""
    root = _xml(data)
    graphs = root.findall(_graph_tag("graph"))
    if root.tag != _graph_tag("graphml") or len(graphs) != 1 or graphs[0].get("edgedefault") != "directed":
        raise ContractError("graphml-profile", "Expected one directed PipingGraph GraphML graph")
    keys = root.findall(_graph_tag("key"))
    declared = {(row.get("id"), row.get("for"), row.get("attr.type")) for row in keys}
    if len(keys) != 3 or len(root) != 4 or declared != {
        ("bundle", "graph", "string"), ("pipinggraph_node", "node", "string"),
        ("pipinggraph_edge", "edge", "string"),
    } or any(len(row) for row in keys):
        raise ContractError("graphml-profile", "Unknown or duplicated declarations in the review GraphML profile")
    view = graphs[0]
    graph = _extract_graph_data(view, "bundle")
    if "nodes" in graph or "edges" in graph:
        raise ContractError("graphml-profile", "Node and edge records must be explicit graph elements")
    graph["nodes"], graph["edges"] = [], []
    for element in view:
        if element.tag == _graph_tag("node"):
            record = _extract_graph_data(element, "pipinggraph_node")
            fields = ("id",)
            dest = "nodes"
        elif element.tag == _graph_tag("edge"):
            record = _extract_graph_data(element, "pipinggraph_edge")
            fields = ("id", "source", "target")
            dest = "edges"
        elif element.tag == _graph_tag("data"):
            continue
        else:
            raise ContractError("graphml-profile", "Unsupported child in the directed review graph")
        if any(element.get(field) is None or element.get(field) != record.get(field) for field in fields):
            raise ContractError("graphml-reference", "GraphML and JSON scoped item or relation identity disagree")
        if element.get("directed") is not None and element.get("directed") != "true":
            raise ContractError("graphml-reference", "A review relation must stay directed")
        graph[dest].append(record)
        if len(graph[dest]) > 10_000:
            raise ContractError("graph-limit", "GraphML exceeds the review graph element limit")
    return validate_bundle(graph)


def _resource(name):
    try:
        data = files("pipinggraph").joinpath("schemas", "dexpi", name).read_bytes()
    except OSError as exc:
        raise ContractError("dexpi-resources", f"Pinned DEXPI resource {name} is unavailable") from exc
    if digest(data) != _RESOURCES[name]:
        raise ContractError("dexpi-resources", f"Pinned DEXPI resource {name} differs from its reviewed digest")
    return data


def _qualify(name, owner):
    if name.startswith("/"):
        return owner + name
    return name


class _OfficialProfile:
    def __init__(self):
        # The pinned official XSD contains an internal character-pattern DTD.
        # No caller XML receives this permission or supplies schema source.
        parser = etree.XMLParser(resolve_entities="internal", no_network=True, load_dtd=False)
        self.xsd = etree.XMLSchema(etree.fromstring(_resource("DEXPI_XML_Schema.xsd"), parser))
        self.classes = {}
        self.builtin = {node.get("name") for node in _xml(_resource("Builtin.xml")) if node.tag.endswith("Type")}
        for model in ("Core", "Plant"):
            self._walk(_xml(_resource(f"{model}.xml")), model, "")
        if any(name not in self.classes or self.classes[name].tag != "ConcreteClass" for name in _PROFILE):
            raise ContractError("dexpi-model", "A supported profile class is absent or abstract in the pinned model")
        for name, allowed in _PROFILE.items():
            if allowed - self.properties(name).keys():
                raise ContractError("dexpi-model", f"Supported profile entry has a property absent from {name}")

    def _walk(self, element, source, package):
        for item in element:
            if item.tag == "Package":
                self._walk(item, source, package + item.get("name") + ".")
            elif item.tag in ("ConcreteClass", "AbstractClass"):
                self.classes[source + "/" + package + item.get("name")] = item

    @lru_cache(maxsize=256)
    def ancestors(self, name):
        item = self.classes[name]
        source = name.split("/", 1)[0]
        supers = {_qualify(parent, source) for parent in item.get("superTypes", "").split()}
        return supers | {ancestor for parent in supers for ancestor in self.ancestors(parent)}

    @lru_cache(maxsize=64)
    def properties(self, name):
        possible = sorted(self.ancestors(name)) + [name]
        return {
            prop.get("name"): (class_name.split("/", 1)[0], prop)
            for class_name in possible for prop in self.classes[class_name]
            if prop.tag in ("CompositionProperty", "ReferenceProperty", "DataProperty")
        }


@lru_cache(maxsize=1)
def _offline_profile():
    return _OfficialProfile()


def _check_property(element, definition, objects, official):
    model, prop = definition
    kind = element.tag
    value_types = {"Components": "CompositionProperty", "References": "ReferenceProperty", "Data": "DataProperty"}
    if value_types.get(kind) != prop.tag:
        return False, 0
    allowed = {_qualify(ref.get("type"), model) for ref in prop.iter("ClassReference")}
    if kind == "References":
        ids = element.get("objects", "").split()
        if any(not item.startswith("#") or item[1:] not in objects for item in ids):
            return False, len(ids)
        values = [objects[item[1:]] for item in ids]
    elif kind == "Components":
        if any(node.tag != "Object" for node in element):
            return False, len(element)
        values = list(element)
    else:
        datatypes = {_qualify(ref.get("type"), model) for ref in prop.iter("DataTypeReference")}
        valid = all(
            "Builtin/" + value.tag in datatypes and value.tag in official.builtin and len(value) == 0
            for value in element
        )
        return valid, len(element)
    valid = all(
        obj.get("type") in official.classes and (
            allowed & (official.ancestors(obj.get("type")) | {obj.get("type")})
        ) for obj in values
    )
    return valid, len(values)


def _property_value(node, name, kind):
    for field in node.iterchildren(kind):
        if field.get("property") == name:
            if kind == "References":
                return field.get("objects", "").lstrip("#")
            return field[0].text if len(field) == 1 else None
    return None


def _object_parent(node):
    parent = node.getparent()
    if parent is None or parent.tag != "Components":
        return None
    return parent.getparent()


def _topology(objects, errors):
    items, pipes, joins = [], [], []
    used_ports = set()
    partner = {}
    for key, node in sorted(objects.items()):
        kind = node.get("type")
        if kind in _TAG_PROPERTY:
            items.append({
                "id": key, "type": kind, "tag": _property_value(node, _TAG_PROPERTY[kind], "Data"),
            })
        if kind == _PIPE:
            owners = {}
            for side in ("Source", "Target"):
                item_id = _property_value(node, side + "Item", "References")
                port_id = _property_value(node, side + "Node", "References")
                item, port = objects.get(item_id), objects.get(port_id)
                if item is None or port is None or _object_parent(port) is not item or port_id in used_ports:
                    errors.append(f"{key}: {side} port ownership or uniqueness fails")
                    continue
                used_ports.add(port_id)
                owner = _object_parent(item) if item.get("type") == _NOZZLE else item
                if owner is None or owner.get("type") not in _TAG_PROPERTY:
                    errors.append(f"{key}: {side} item is outside the projection")
                    continue
                owners[side] = owner.get("id")
            if len(owners) == 2:
                pipes.append({"id": key, "source": owners["Source"], "target": owners["Target"]})
        if kind == _MATE:
            connector = _object_parent(node)
            dest = _property_value(node, "ReferencedConnector", "References")
            if connector is None or dest not in objects or connector.get("id") in partner:
                errors.append(f"{key}: connector reference has no unique local mate")
                continue
            partner[connector.get("id")] = dest
    for item in items:
        if item["type"] not in (_IN, _OUT):
            continue
        key = item["id"]
        mate = partner.get(key)
        if mate is None or partner.get(mate) != key or objects[mate].get("type") != (_IN if item["type"] == _OUT else _OUT):
            errors.append(f"{key}: expected a reciprocal continuation with the opposite direction")
        elif item["type"] == _OUT:
            joins.append({"source": key, "target": mate})
    return {"items": items, "pipes": pipes, "continuations": joins}


def _profile_semantics(root, official):
    errors = []
    imports = [(node.get("prefix"), node.get("source")) for node in root.findall("Import")]
    roots = root.findall("Object")
    if root.tag != "Model" or dict(imports) != _IMPORTS or len(imports) != len(_IMPORTS):
        errors.append("Model imports must be the pinned Core and Plant 2.0.1 resources")
    if any(node.tag not in ("Import", "Object") for node in root) or len(roots) != 1 or roots[0].get("type") != _ENG:
        errors.append("Expected one closed EngineeringModel and no locally defined classes")
    objects = {}
    for node in root.iter("Object"):
        key = node.get("id")
        if not key or key in objects:
            errors.append("Each object requires a unique local instance ID")
        else:
            objects[key] = node
    for key, node in objects.items():
        if len(errors) >= 200:
            break
        name = node.get("type")
        if name not in _PROFILE:
            errors.append(f"{key}: type {name} is outside the supported process profile")
            continue
        properties = official.properties(name)
        counts = Counter()
        seen = set()
        for element in node:
            key_name = element.get("property")
            if key_name not in _PROFILE[name] or key_name in seen:
                errors.append(f"{key}: property {key_name} is duplicated or outside the profile")
                continue
            seen.add(key_name)
            valid, count = _check_property(element, properties[key_name], objects, official)
            counts[key_name] += count
            if not valid:
                errors.append(f"{key}: property {key_name} has an invalid type or reference")
        for key_name, (_, prop) in properties.items():
            minimum = int(prop.get("lower", "0"))
            maximum = prop.get("upper")
            if counts[key_name] < minimum or (maximum is not None and counts[key_name] > int(maximum)):
                errors.append(f"{key}: property {key_name} violates official multiplicity")
    topology = _topology(objects, errors)
    if sum(node.get("type") == _PLANT for node in objects.values()) != 1:
        errors.append("Expected one PlantModel in the supported projection")
    if not topology["pipes"] and not topology["continuations"]:
        errors.append("The process projection has no typed relation to exchange")
    return topology, errors[:200]


def validate_dexpi_xml(data: bytes) -> dict:
    """Validate XML structure, the pinned process profile and local typed topology."""
    result = {"ok": False, "xsd_ok": False, "semantic_ok": False, "schema_sha256": None, "errors": [], "topology": None}
    try:
        root = _xml(data)
        official = _offline_profile()
        result["schema_sha256"] = _RESOURCES["DEXPI_XML_Schema.xsd"]
        try:
            official.xsd.assertValid(root)
        except etree.DocumentInvalid as exc:
            result["errors"] = [f"line {item.line}: {item.message}" for item in list(exc.error_log)[:100]]
            return result
        result["xsd_ok"] = True
        result["topology"], result["errors"] = _profile_semantics(root, official)
        result["semantic_ok"] = not result["errors"]
        result["ok"] = result["semantic_ok"]
    except (ContractError, etree.XMLSyntaxError, etree.XMLSchemaParseError, KeyError, ValueError) as exc:
        result["errors"] = [str(exc)]
    return result


def _ident(prefix, claim_id):
    return prefix + "_" + digest(claim_id.encode("utf-8"))[:28]


def _object(parent, kind, key, property_name=None):
    if property_name is not None:
        holder = next((child for child in parent.iterchildren("Components") if child.get("property") == property_name), None)
        if holder is None:
            holder = etree.SubElement(parent, "Components", property=property_name)
        parent = holder
    return etree.SubElement(parent, "Object", type=kind, id=key)


def _data(element, name, value, kind="String"):
    etree.SubElement(etree.SubElement(element, "Data", property=name), kind).text = value


def _reference(element, name, target):
    etree.SubElement(element, "References", property=name, objects="#" + target.get("id"))


def _item_classes(graph, edges):
    nodes = {row["id"]: row for row in graph["nodes"]}
    ports = {row["node_id"]: row for row in graph["connectors"]}
    endpoint_ids = {row[side] for row in edges for side in ("source", "target")}
    items, errors = {}, []
    for key in sorted(endpoint_ids):
        node = nodes[key]
        name = node["label"].split(maxsplit=1)
        if key in ports:
            port = ports[key]
            if port["direction"] not in ("in", "out") or port["medium"] != "process":
                errors.append(f"{key}: unsupported process continuation")
                continue
            # A witnessed line ID isn't a connector number. Keep it in the
            # evidence sidecar until the profile also maps line systems.
            cls, tag = (_IN if port["direction"] == "in" else _OUT), None
        elif node["origin"] == "explicit" and name and name[0].upper() in _SUPPORTED_EXPLICIT:
            cls = _SUPPORTED_EXPLICIT[name[0].upper()]
            tag = node["tag"]
        else:
            errors.append(f"{key}: class is outside the explicit process vocabulary")
            continue
        items[key] = {"id": _ident("item", key), "type": cls, "tag": tag}
    return items, errors


def _network_components(items, edges):
    adjacent = defaultdict(set)
    for row in edges:
        a, b = row["source"], row["target"]
        adjacent[a].add(b)
        adjacent[b].add(a)
    pending = set(items)
    while pending:
        group = set()
        search = [min(pending)]
        while search:
            item = search.pop()
            if item in group:
                continue
            pending.remove(item)
            group.add(item)
            search.extend(adjacent[item] - group)
        yield sorted(group)


def _serialize_projection(selection_sha, edges, items, export_time):
    uri = "urn:fasl:pipinggraph:" + selection_sha
    root = etree.Element("Model", name="PipingGraphProcess", uri=uri)
    for prefix, source in _IMPORTS.items():
        etree.SubElement(root, "Import", prefix=prefix, source=source)
    engineering = _object(root, _ENG, "engineering")
    _data(engineering, "ExportDateTime", export_time, "DateTime")
    _data(engineering, "OriginatingSystemName", "PipingGraph")
    _data(engineering, "OriginatingSystemVendorName", "CAOS")
    _data(engineering, "OriginatingSystemVersion", VERSION)
    plant = _object(engineering, _PLANT, "plant", "ConceptualModel")
    parents, containers, claims = {}, {}, {}
    for group in _network_components(items, edges):
        sys_id = _ident("system", group[0])
        system = _object(plant, _SYSTEM, sys_id, "PipingNetworkSystems")
        segment = _object(system, _SEGMENT, _ident("segment", group[0]), "Segments")
        for key in group:
            spec = items[key]
            equipment = spec["type"] in (_TANK, _PUMP)
            obj = _object(plant if equipment else segment, spec["type"], spec["id"], "TaggedPlantItems" if equipment else "Items")
            if spec["tag"]:
                _data(obj, _TAG_PROPERTY[spec["type"]], spec["tag"])
            parents[key], containers[key] = obj, segment
            claims[key] = spec["id"]
    pipes, joins = [], []
    for edge in sorted(edges, key=lambda row: row["id"]):
        a, b = edge["source"], edge["target"]
        first, second = parents[a], parents[b]
        if edge["scope"] == "continuation":
            for x, y, suffix in ((first, second, "out"), (second, first, "in")):
                ref = _object(x, _MATE, _ident("ref", edge["id"] + suffix), "ConnectorReference")
                _reference(ref, "ReferencedConnector", y)
            joins.append({"source": items[a]["id"], "target": items[b]["id"]})
            claims[edge["id"]] = _ident("ref", edge["id"] + "out")
            continue
        pipe_id = _ident("pipe", edge["id"])
        pipe = _object(containers[a], _PIPE, pipe_id, "Connections")
        for side, key, obj in (("Source", a, first), ("Target", b, second)):
            if items[key]["type"] in (_TANK, _PUMP):
                obj = _object(obj, _NOZZLE, _ident("nozzle", edge["id"] + side), "Nozzles")
            port = _object(obj, _PORT, _ident("terminal", edge["id"] + side), "Nodes")
            _reference(pipe, side + "Item", obj)
            _reference(pipe, side + "Node", port)
        claims[edge["id"]] = pipe_id
        pipes.append({"id": pipe_id, "source": items[a]["id"], "target": items[b]["id"]})
    expected = {
        "items": sorted(items.values(), key=lambda row: row["id"]),
        "pipes": sorted(pipes, key=lambda row: row["id"]),
        "continuations": sorted(joins, key=lambda row: row["source"]),
    }
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, pretty_print=True), expected, claims


def _loss(claim, field, reason, required=False):
    return {"claim_id": claim, "field": field, "reason": reason, "required": required}


def _projection_selection(graph, context, required_claim_ids):
    edges = {row["id"]: row for row in graph["edges"]}
    ports = {row["id"]: row for row in graph["connectors"]}
    nodes_to_port = {row["node_id"]: row for row in ports.values()}
    sheets = {row["id"]: row for row in graph["sheets"]}
    chosen = {}
    aliases = {}
    conflicts = []
    floor_applied = graph["schema_version"] == EVIDENCE_GRAPH_FLOOR_VERSION
    for candidate in graph["candidates"]:
        if floor_applied and UTILITY_FLOOR_REASON in candidate["reasons"]:
            continue
        edge = continuation_edge(candidate, ports, "review-selection")
        aliases[candidate["id"]] = edge["id"]
        states = (_review_state(context, candidate["id"]), _review_state(context, edge["id"]))
        if "accepted" in states and "rejected" in states:
            conflicts.append("Conflicting current decisions for a candidate and its emitted continuation")
        if states[0] == "accepted":
            chosen[candidate["id"]] = {**edge, "id": candidate["id"]}
    available = {**edges, **chosen}
    default = {
        edge_id for edge_id in available
        if _review_state(context, edge_id) != "rejected"
    }
    # In the default projection an accepted candidate replaces its identical emitted edge.
    # Keeping both would duplicate an endpoint, while keeping the unreviewed alias would
    # disagree with connectivity. Explicit requested IDs retain their exact review unit.
    for candidate_id in chosen:
        default.discard(aliases[candidate_id])
    if required_claim_ids is not None:
        if not isinstance(required_claim_ids, (list, tuple, set)) or any(not isinstance(item, str) for item in required_claim_ids):
            raise ContractError("projection-scope", "Required claim IDs must be a bounded collection of IDs")
        if len(required_claim_ids) > 10_000:
            raise ContractError("projection-scope", "Projection selection exceeds the graph claim bound")
    requested = default if required_claim_ids is None else set(required_claim_ids)
    selection, errors, losses = [], list(conflicts), []
    if not requested:
        errors.append("No supported process relation was selected for the projection")
    if requested - available.keys():
        errors.append("Required claims have no present typed relation or accepted continuation candidate")
    active_ports = set()
    for edge_id, row in sorted(available.items()):
        required = edge_id in requested
        if not required:
            losses.append(_loss(edge_id, "relation", "Relation lies outside the selected exchange projection"))
            continue
        if row["kind"] != "process" or row["direction"] != "forward":
            losses.append(_loss(edge_id, "relation", "Required relation is not a witnessed directed process connection", True))
        if row["scope"] == "continuation":
            a, b = nodes_to_port[row["source"]], nodes_to_port[row["target"]]
            actual = _pair(a, b, sheets)
            selected_ports = {a["id"], b["id"]}
            if active_ports & selected_ports or not actual["qualifies"]:
                losses.append(_loss(edge_id, "continuation", "Continuation lacks reciprocal active references or reuses an endpoint", True))
            active_ports |= selected_ports
        selection.append(row)
    required_ports = {
        port["id"] for port in ports.values()
        if port["medium"] in ("process", "unknown") and (
            required_claim_ids is None or any(row[side] == port["node_id"] for row in selection for side in ("source", "target"))
        )
    }
    for port in ports.values():
        if port["id"] not in active_ports:
            required = port["id"] in required_ports
            losses.append(_loss(port["id"], "continuation", "Unresolved or excluded continuation retained in the review bundle", required))
    if graph["inference"] is not None and any(row["scope"] == "continuation" for row in selection):
        run = graph["inference"]
        if run["method"] != "selective" or run["rule_version"] != RULE_VERSION:
            errors.append("Use the reciprocal selective profile for engineering continuation projection")
    if any(sheet["status"] == "unsupported" for sheet in sheets.values()) and required_claim_ids is None:
        errors.append("Selected drawing issue includes a sheet without supported vector evidence")
    return selection, errors, losses


def _record_losses(graph, selection, items, losses):
    losses.extend(_loss(None, field, "The review bundle and its digests preserve this field") for field in (
        "manifest", "documents", "sheets", "evidence", "candidates", "models", "inference", "review",
        "findings", "source_verification", "coordinate_frames", "revision_and_issue_identity",
    ))
    losses.extend(_loss(row["id"], "node", "Node is outside the selected process projection")
                  for row in graph["nodes"] if row["id"] not in items)
    losses.extend(_loss(row["id"], "line_id", "Printed line identifier is retained in the review bundle")
                  for row in graph["connectors"] if row["node_id"] in items and row["line_id"] is not None)
    for edge in selection:
        if edge["scope"] != "local":
            continue
        for key in (edge["source"], edge["target"]):
            if key in items and items[key]["type"] in (_TANK, _PUMP):
                losses.append(_loss(edge["id"], "terminal-port-geometry", "ProcessNozzle and PipingNode are synthesized placeholders without measured nozzle geometry"))


def _consumer_result(consumer, xml, topology, schema_hash):
    if not callable(consumer):
        return False, None
    try:
        data = consumer(xml)
    except Exception:
        return False, None
    if not isinstance(data, dict) or set(data) != {"tool", "version", "xml_sha256", "schema_sha256", "topology"}:
        return False, None
    tool, version = data["tool"], data["version"]
    if not isinstance(tool, str) or not isinstance(version, str) or not tool.strip() or not version.strip() or (
        tool.casefold().startswith("pipinggraph")
    ):
        return False, None
    same = (
        data["xml_sha256"] == digest(xml) and data["schema_sha256"] == schema_hash
        and data["topology"] == topology
    )
    return same, {key: data[key] for key in ("tool", "version", "xml_sha256", "schema_sha256")}


def _reproduces_inference(graph):
    run = graph["inference"]
    if run is None:
        return True
    minimum = run.get("minimum_utility_micro")
    try:
        replay = reconstruct(
            graph, method=run["method"], epsilon=run["epsilon_micro"] / UTILITY_SCALE,
            unmatched={
                row["connector_id"]: row["utility_micro"] / UTILITY_SCALE for row in run["unmatched_utilities"]
            },
            scores={row["id"]: row["utility_micro"] / UTILITY_SCALE for row in graph["candidates"]},
            require_reciprocity=run["rule_version"] != RESEARCH_RULE_VERSION,
            minimum_utility=None if minimum is None else minimum / UTILITY_SCALE,
        )
    except ContractError:
        return False
    return replay["schema_version"] == graph["schema_version"] and all(
        content_hash(graph[key]) == content_hash(replay[key]) for key in ("candidates", "inference")
    )


def export_dexpi(
    bundle: dict, *, source_pdfs: dict[str, bytes] | None = None, review_session: ReviewSession | None = None,
    consumer=None, required_claim_ids=None,
) -> tuple[bytes | None, dict, bytes]:
    """Return native XML candidate or admitted exchange, receipt, and lossless evidence sidecar."""
    graph = validate_bundle(bundle)
    errors = []
    checks = {"source": "failed", "review": "failed", "profile": "failed",
              "xsd": "not-run", "semantic": "not-run", "consumer": "not-run"}
    try:
        graph = validate_bundle(graph, source_pdfs=source_pdfs)
    except ContractError as exc:
        errors.append(str(exc))
    if graph["source_verification"]["status"] == "verified":
        checks["source"] = "passed"
    else:
        errors.append("Exact source PDF bytes and native observation replay are required")
    context = review_context(graph, session=review_session)
    selection, profile_errors, losses = _projection_selection(graph, context, required_claim_ids)
    replay_required = graph["schema_version"] == EVIDENCE_GRAPH_FLOOR_VERSION or any(
        row["scope"] == "continuation" for row in selection
    )
    if replay_required and not _reproduces_inference(graph):
        profile_errors.append("Recorded continuation inference does not reproduce from its declared utilities and policy")
    items, class_errors = _item_classes(graph, selection)
    _record_losses(graph, selection, items, losses)
    profile_errors.extend(class_errors)
    if any(row["required"] for row in losses):
        profile_errors.append("Required projection claim is unresolved or unsupported")
    if profile_errors:
        errors.extend(profile_errors)
    else:
        checks["profile"] = "passed"
    lacking_review = [edge["id"] for edge in selection if _review_state(context, edge["id"]) != "accepted"]
    if lacking_review or not selection:
        errors.append("Current local review required for every selected relation" + (
            ": " + ", ".join(lacking_review[:8]) if lacking_review else ""
        ))
    else:
        checks["review"] = "passed"
    xml = None
    topology, mapped, used_consumer = None, {}, None
    xsd_hash = None
    graph_sha = fingerprint(graph)
    selected_ids = sorted(row["id"] for row in selection)
    selection_sha = content_hash({
        "graph_sha256": graph_sha, "profile": DEXPI_PROFILE, "selected_ids": selected_ids,
    })
    if not errors:
        export_time = max(context[3][edge["id"]]["timestamp"] for edge in selection)
        try:
            xml, expected, mapped = _serialize_projection(selection_sha, selection, items, export_time)
            validation = validate_dexpi_xml(xml)
            xsd_hash = validation["schema_sha256"]
            checks["xsd"] = "passed" if validation["xsd_ok"] else "failed"
            topology = validation["topology"]
            semantic = validation["semantic_ok"] and topology == expected
            checks["semantic"] = "passed" if semantic else "failed"
            errors.extend(validation["errors"])
            if validation["ok"] and not semantic:
                errors.append("Profile readback differs from the selected typed topology")
        except (KeyError, ValueError, etree.LxmlError) as exc:
            errors.append(f"Native serialization failed: {type(exc).__name__}")
    status = "refused" if errors or xml is None else "candidate"
    if status == "candidate" and consumer is not None:
        same, used_consumer = _consumer_result(consumer, xml, topology, xsd_hash)
        checks["consumer"] = "passed" if same else "failed"
        if same:
            status = "admitted"
        else:
            status = "refused"
            errors.append("Independent consumer did not reproduce the exact supported topology and artifact digests")
    if status == "refused":
        xml = None
    if len(losses) > 10_000:
        # Receipts may group evidence-only omitted categories, but preserve the
        # full record list in the sidecar and explicitly refuse the overrun.
        errors.append("Exchange loss list exceeds the receipt bound. See the complete loss sidecar.")
        status, xml = "refused", None
    sidecar = json_bytes({
        "schema_version": VERSION, "profile": DEXPI_PROFILE, "graph_sha256": graph_sha,
        "issue_sha256": graph["issue_sha256"], "graph": graph, "mapping": mapped,
        "source_resources": dict(_RESOURCES), "selected_claim_ids": selected_ids,
        "selection_sha256": selection_sha,
        "topology": topology, "losses": losses, "consumer": used_consumer,
    })
    receipt = {
        "schema_version": VERSION, "profile": DEXPI_PROFILE, "status": status,
        "graph_sha256": graph_sha, "issue_sha256": graph["issue_sha256"],
        "xml_sha256": digest(xml) if xml is not None else None, "schema_sha256": xsd_hash,
        "topology_sha256": content_hash(topology) if topology is not None else None,
        "sidecar_sha256": digest(sidecar), "checks": checks,
        "errors": [error[:1024] for error in errors[:10_000]], "losses": losses[:10_000],
    }
    validate_contract("exchange-receipt", receipt)
    return xml, receipt, sidecar
