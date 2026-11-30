import json,sys
p=json.load(sys.stdin)
r=p.get('tool_response')
with open(sys.argv[1],'a') as f:
    f.write(json.dumps({'event':p.get('hook_event_name'),'cmd':(p.get('tool_input') or {}).get('command'),
      'response_type':type(r).__name__,'response_keys':sorted(r) if isinstance(r,dict) else None,
      'response_preview':(json.dumps(r)[:300]),'error':str(p.get('error'))[:300],'extra_keys':sorted(p)})+'\n')
