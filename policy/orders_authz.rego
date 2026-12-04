package orders_authz

import rego.v1

default allow := false

allow if {
    reason == "ALLOW_REGION"
}

region := input.principal.region if {
    allow
}

_valid_principal if {
    is_object(input.principal)
    is_string(input.principal.principal_id)
    input.principal.principal_id == input.request.principal_id
}

reason := "UNKNOWN_PRINCIPAL" if {
    not _valid_principal
} else := "ROLE_DENIED" if {
    input.principal.role != "agent"
} else := "ACTION_DENIED" if {
    input.request.action != "read"
} else := "RESOURCE_DENIED" if {
    input.request.resource != "orders_agent"
} else := "REGION_DENIED" if {
    not is_string(input.principal.region)
} else := "REGION_DENIED" if {
    input.principal.region == ""
} else := "REGION_DENIED" if {
    input.request.region != input.principal.region
} else := "ALLOW_REGION"
