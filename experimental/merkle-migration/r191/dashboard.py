"""R191 native local operator dashboard; no listener, no automatic approval."""
import hashlib, json, os, queue, subprocess, sys, threading
from pathlib import Path
from ctxvyr_cognitive.gateway import private_read
from ctxvyr_cognitive.selector import unique_object
from launch_project import directory

HERE=Path(__file__).resolve().parent
FIELDS=('project','sequence','head','expires_at','catalog_valid','constraints','state','checkpoint','reserved')

class Controller:
    def __init__(self,private):
        if sys.platform!='linux' or os.geteuid()==0:raise ValueError('nonroot Linux service required')
        self.private=directory(private,0o700)
        if self.private.name!='private':raise ValueError('private directory required')
    def call(self,*args):
        r=subprocess.run([sys.executable,'-B',str(HERE/'ctxvyr_admin.py'),str(self.private),*args],capture_output=True,text=True,check=False)
        if r.returncode!=0:raise ValueError('operation refused; inspect project using CLI')
        return json.loads(r.stdout,object_pairs_hook=unique_object)
    def status(self):
        s=self.call('status');return {k:s[k] for k in FIELDS if k in s}
    def preview(self,action):
        if action not in ('onboard','renew'):raise ValueError('unsupported operation')
        path=self.private/('import.json' if action=='onboard' else 'renew.json')
        raw=private_read(path,2*1024*1024 if action=='onboard' else 65536)
        s=json.loads(raw,object_pairs_hook=unique_object)
        if s['project']!=self.private.parent.name:raise ValueError('project mismatch')
        return dict(action=action,project=s['project'],expires_at=s['expires_at'],sha256=hashlib.sha256(raw).hexdigest())
    def apply(self,preview):
        if self.preview(preview['action'])!=preview:raise ValueError('input changed; review again')
        s=self.call(preview['action'],preview['sha256'])
        return {k:s[k] for k in ('project','sequence','head','expires_at','constraints','status') if k in s}

class Dashboard:
    def __init__(self,root,controller,confirm=None):
        import tkinter as tk
        from tkinter import ttk,messagebox
        self.root=root;self.controller=controller;self.confirm=confirm or messagebox.askyesno;self.jobs=queue.Queue();self.busy=False
        root.title('CTXVYR | Administration locale');root.geometry('720x510');root.minsize(620,440)
        frame=ttk.Frame(root,padding=20);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='CTXVYR',font=('TkDefaultFont',24,'bold')).pack(anchor='w')
        ttk.Label(frame,text='Administration locale  |  '+controller.private.parent.name).pack(anchor='w',pady=(0,16))
        self.output=tk.Text(frame,height=15,wrap='word',state='disabled',font=('TkFixedFont',10));self.output.pack(fill='both',expand=True)
        controls=ttk.Frame(frame);controls.pack(fill='x',pady=12)
        self.buttons=[]
        for title,fn in [('Actualiser',lambda:self.run(controller.status)),('Importer',lambda:self.review('onboard')),('Renouveler',lambda:self.review('renew'))]:
            b=ttk.Button(controls,text=title,command=fn);b.pack(side='left',padx=(0,8));self.buttons.append(b)
        self.note=ttk.Label(frame,text='État du propriétaire ≠ contrôle de santé. Démarrage et approbations via CLI.',wraplength=620);self.note.pack(anchor='w')
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.render({'info':'Actualiser pour lire le registre authentifié.'})
    def render(self,obj):
        self.output.configure(state='normal');self.output.delete('1.0','end');self.output.insert('1.0',json.dumps(obj,ensure_ascii=False,indent=2));self.output.configure(state='disabled')
    def run(self,fn,done=None):
        if self.busy:return
        self.busy=True
        for b in self.buttons:b.configure(state='disabled')
        def worker():
            try:self.jobs.put((True,fn()))
            except Exception:self.jobs.put((False,{'error':'Opération refusée ou indisponible. Consulter la CLI.'}))
        threading.Thread(target=worker,daemon=False).start()
        self.root.after(50,lambda:self.poll(done))
    def poll(self,done):
        try:ok,result=self.jobs.get_nowait()
        except queue.Empty:self.root.after(50,lambda:self.poll(done));return
        self.busy=False
        for b in self.buttons:b.configure(state='normal')
        self.render(result)
        if ok and done:done(result)
    def review(self,action):
        def ask(p):
            if self.confirm('Confirmer explicitement',json.dumps(p,ensure_ascii=False,indent=2)):
                self.run(lambda:self.controller.apply(p))
        self.run(lambda:self.controller.preview(action),ask)
    def close(self):
        if not self.busy:self.root.destroy()

def main():
    import argparse, tkinter as tk
    p=argparse.ArgumentParser();p.add_argument('private');a=p.parse_args()
    try:
        c=Controller(a.private);root=tk.Tk();Dashboard(root,c);root.mainloop()
    except (ValueError,OSError,tk.TclError):print('dashboard refused',file=sys.stderr);return 2
    return 0
if __name__=='__main__':sys.exit(main())
