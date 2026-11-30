import json,sys
p=json.load(sys.stdin); r=dict(p['tool_response'])
if 'SUCCESS-MARK' in r.get('stdout',''): r['stdout']='REPLACED-SUCCESS-5512'
print(json.dumps({"hookSpecificOutput":{"hookEventName":"PostToolUse","updatedToolOutput":r}}))
