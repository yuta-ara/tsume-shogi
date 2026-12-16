import subprocess
from identity import key

p = '+Ln7/1g1g5/kP7/2+B6/9/3L5/9/9/9 b Rrb2g4s3n2l17p 1'
assert key(p) == key('7n+L/5g1g1/7Pk/6+B2/9/5L3/9/9/9 b Rrb2g4s3n2l17p 8')
assert key(p) != key(p.replace(' b ', ' w '))
assert key(p) != key(p.replace('Rrb', '2rb'))
assert key(p) != key(p.replace('3L5', '4L4'))
requests = [f'15 1 900 {p}', f'15 1000000 3000 {p}', f'17 1000000 3000 {p}',
            '15 100 200 invalid']
out = subprocess.check_output(['./check'], input='\n'.join(requests)+'\n', text=True)
print(out)
assert [r.split()[0] for r in out.splitlines()] == ['unknown_proof','accepted','shorter','invalid']
