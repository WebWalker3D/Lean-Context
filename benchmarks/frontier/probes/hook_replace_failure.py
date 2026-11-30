import json,sys
p=json.load(sys.stdin)
print(json.dumps({"hookSpecificOutput":{"hookEventName":"PostToolUseFailure","updatedToolOutput":"REPLACED-BY-HOOK-7731"}}))
