#!/usr/bin/env bash
set -euo pipefail
schema=docs/comparison.schema.json
example=docs/example.json
check-jsonschema --check-metaschema "$schema"
check-jsonschema --schemafile "$schema" "$example"
file=$(mktemp --suffix=.json)
trap 'rm -f "$file"' EXIT
jq '.status="invalid" | .coordinates=[]' "$example" > "$file"
check-jsonschema --schemafile "$schema" "$file"
cases=(
  'del(.baseline)' '.study="bad"' '.scope="training"' '.coordinates=[]'
  '.coordinates[0].delta=-1' '.coordinates[1].delta=0'
  '.coordinates[0].role="optional"' '.coordinates += [.coordinates[0]]'
  '.gates[0].verdict="gain"' '.evidence="relative"' '.score=42'
)
i=0
for mutation in "${cases[@]}"; do
  echo "Rejecting $((++i))/${#cases[@]} at ${SECONDS}s $mutation"
  jq "$mutation" "$example" > "$file"
  result=0
  check-jsonschema --schemafile "$schema" "$file" || result=$?
  test "$result" -eq 1
done
