"""R114 experimental authenticated sorted constraint projection, not whole-file integrity."""
from bisect import bisect_left
from hashlib import sha256
import json


def canonical(obj):
    return json.dumps(obj,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode('ascii')


def hash_bytes(data):
    return sha256(data).digest()

EMPTY=hash_bytes(b'\x02')


def leaf(row):
    if type(row) is not tuple or len(row)!=3:
        raise ValueError('invalid row')
    key,status,value=row
    if type(key) is not str or not key.strip() or len(key)>128:
        raise ValueError('invalid key')
    if not ((status=='available' and type(value) is str) or (status=='expired' and value is None)):
        raise ValueError('invalid status or value')
    return hash_bytes(b'\x00'+canonical(row))


def node(left,right):
    return hash_bytes(b'\x01'+left+right)


class Tree:
    def __init__(self,rows):
        self.rows=tuple(rows)
        self.keys=tuple(row[0] for row in self.rows)
        if any(a>=b for a,b in zip(self.keys,self.keys[1:])):
            raise ValueError('keys not strictly sorted')
        n=len(self.rows); width=1<<max(0,(n-1).bit_length()) if n else 1
        self.levels=[[leaf(r) for r in self.rows]+[EMPTY]*(width-n)]
        while len(self.levels[-1])>1:
            level=self.levels[-1]
            self.levels.append([node(level[i],level[i+1]) for i in range(0,len(level),2)])
    def descriptor(self):
        return dict(count=len(self.rows),root=self.levels[-1][0].hex())
    def member(self,i):
        if not 0<=i<len(self.rows):raise ValueError('index')
        path=[]; pos=i
        for level in self.levels[:-1]:
            path.append(level[pos^1]);pos//=2
        return (i,self.rows[i],tuple(path))
    def prove(self,key):
        i=bisect_left(self.keys,key)
        if i<len(self.keys) and self.keys[i]==key:return ('member',self.member(i))
        return ('absent',self.member(i-1) if i else None,self.member(i) if i<len(self.keys) else None)


def verify_member(proof,desc):
    if type(proof) is not tuple or len(proof)!=3:raise ValueError('member structure')
    index,row,path=proof;n=desc['count']
    if type(n) is not int or n<1 or type(index) is not int or not 0<=index<n or type(path) is not tuple or len(path)!=(n-1).bit_length():raise ValueError('proof extent')
    h=leaf(row); pos=index
    for sibling in path:
        if type(sibling) is not bytes or len(sibling)!=32:raise ValueError('sibling')
        h=node(sibling,h) if pos&1 else node(h,sibling);pos//=2
    if h.hex()!=desc['root']:raise ValueError('root mismatch')
    return index,row


def verify(key,proof,desc):
    if type(key) is not str or not key.strip() or len(key)>128:raise ValueError('key')
    if type(proof) is not tuple or not proof:raise ValueError('proof')
    if proof[0]=='member' and len(proof)==2:
        _,row=verify_member(proof[1],desc)
        if row[0]!=key:raise ValueError('wrong key')
        return dict(key=key,status=row[1],value=row[2])
    if proof[0]!='absent' or len(proof)!=3:raise ValueError('proof type')
    n=desc['count'];left,right=proof[1:]
    if n==0:
        if left is not None or right is not None or desc['root']!=EMPTY.hex():raise ValueError('empty proof')
    else:
        a=verify_member(left,desc) if left is not None else None
        b=verify_member(right,desc) if right is not None else None
        if a is None and b is None:raise ValueError('no witnesses')
        if a is not None and not a[1][0]<key:raise ValueError('left bound')
        if b is not None and not key<b[1][0]:raise ValueError('right bound')
        if a is None and b[0]!=0:raise ValueError('first index')
        if b is None and a[0]!=n-1:raise ValueError('last index')
        if a is not None and b is not None and a[0]+1!=b[0]:raise ValueError('not adjacent')
    return dict(key=key,status='missing',value=None)


def manifest_pin(manifest):return sha256(canonical(manifest)).hexdigest()


def lookup(manifest,pin,project,as_of,keys,provider):
    """Trusted root pin, untrusted proof provider. No source-file or freshness guarantee."""
    try:
        if manifest_pin(manifest)!=pin or manifest['schema']!='r114-projection-v1' or manifest['project']!=project or manifest['as_of']!=as_of:raise ValueError('scope pin')
        if type(keys) is not list or not 1<=len(keys)<=16 or len(set(keys))!=len(keys):raise ValueError('scope')
        segments=manifest['segments']; rows=[]
        for key in keys:
            if type(key) is not str or not key.strip() or len(key)>128:raise ValueError('key')
            i=int.from_bytes(hash_bytes(key.encode('utf8'))[:8],'big')%len(segments)
            rows.append(verify(key,provider(i,key),segments[i]))
        return dict(status='accepted',response=dict(results=rows,action_authorized=False),action_authorized=False)
    except Exception:
        return dict(status='unavailable',response=None,action_authorized=False,reason='verification')
