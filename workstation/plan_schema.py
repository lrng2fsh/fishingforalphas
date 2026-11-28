"""Describe the current research tool registry to schema-capable planners."""


def record(properties, required=None):
    return {"type": "object", "properties": properties, "additionalProperties": False,
            "required": list(properties) if required is None else required}


def plan_schema(catalog, max_steps):
    text = {"type": "string"}
    integer = {"type": "integer"}
    number = {"type": "number"}
    reference = record({"step": {"type": "integer", "minimum": 0},
                        "path": {"type": "array", "items": {"anyOf": [text, integer]},
                                 "minItems": 1, "maxItems": 8}})
    payoff_leg = record({"right": {"enum": ["call", "put"]}, "quantity": integer,
                         "strike": text, "premium": text})
    scenario_leg = {"type": "array", "items": {"anyOf": [text, number]},
                    "minItems": 6, "maxItems": 6}
    types = {"string": text, "url": text, "date": text, "integer": integer,
             "number": number, "boolean": {"type": "boolean"},
             "integers": {"type": "array", "items": integer, "minItems": 1, "maxItems": 20},
             "rows": {"type": "array", "items": scenario_leg, "minItems": 1, "maxItems": 12},
             "payoff_legs": {"type": "array", "items": payoff_leg, "minItems": 1, "maxItems": 12}}
    variants = []
    for name, tool in catalog.items():
        fields = tool["arguments"]
        properties = {key.rstrip("?"): {"anyOf": [types[kind], {"$ref": "#/$defs/reference"}]}
                      for key, kind in fields.items()}
        arguments = record(properties, [key for key in fields if not key.endswith("?")])
        variants.append(record({"tool": {"const": name}, "arguments": arguments}))
    steps = {"type": "array", "items": {"anyOf": variants}, "minItems": 1, "maxItems": max_steps}
    return {"$defs": {"reference": reference},
            "anyOf": [record({"steps": steps}), record({"clarification": text})]}
