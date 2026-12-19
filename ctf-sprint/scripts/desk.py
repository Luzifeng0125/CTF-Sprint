"""A local four-question desk. Tk stays on the main thread."""
from __future__ import annotations

import json
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

from sprint import DEMO, STATUS, describe, load_batch, run, validate

BG = '#f0f4f7'
INK = '#172c42'
MUTED = '#51667b'
BLUE = '#1458b8'
LIGHT = '#e5efff'
RULE = '#d3dee9'
FONT = 'Microsoft YaHei UI'


def label(parent, s, size=10, bold=False, fg=INK, **kw):
    return tk.Label(parent, text=s, bg=parent.cget('bg'), fg=fg, bd=0,
                    font=(FONT, size, 'bold' if bold else 'normal'), **kw)


def button(parent, s, fn, primary=False, small=False):
    return tk.Button(parent, text=s, command=fn, font=(FONT, 9 if small else 10, 'bold'),
                     fg='white' if primary else BLUE, bg=BLUE if primary else LIGHT,
                     activebackground='#10468e' if primary else '#cfdffa', activeforeground='white' if primary else BLUE,
                     relief='flat', cursor='hand2', bd=0, highlightthickness=0,
                     padx=9 if small else 15, pady=3 if small else 6)


def entry(parent, var, width):
    return tk.Entry(parent, textvariable=var, width=width, bg='#f5f8fc', fg=INK, bd=0,
                    highlightthickness=1, highlightbackground=RULE, highlightcolor=BLUE,
                    insertbackground=INK, font=(FONT,10))


class Card:
    def __init__(self, parent, index, on_edit):
        self.number = index + 1
        self.files = []
        self.edited = on_edit
        self.box = box = tk.Frame(parent, bg='white', padx=13, pady=9,
                                  highlightthickness=1, highlightbackground=RULE)
        box.grid(row=index//2,column=index%2, sticky='nsew', padx=(0,6) if index%2==0 else (6,0), pady=5)
        title = tk.Frame(box, bg='white')
        title.pack(fill='x')
        label(title, f'{self.number:02}', 11, True, BLUE).pack(side='left', padx=(0,9))
        self.name = tk.StringVar(value=f'Q{self.number}')
        self.prefix = tk.StringVar()
        self.title = entry(title, self.name, 14)
        self.title.pack(side='left', fill='x', expand=True, ipady=2)
        label(title, '前缀', 9, fg=MUTED).pack(side='left', padx=(10,5))
        self.pref = entry(title, self.prefix, 9)
        self.pref.pack(side='left', ipady=2)
        self.add = button(title, '＋ 附件', self.choose, small=True)
        self.add.pack(side='left', padx=(9,0))
        self.text = tk.Text(box, height=2, wrap='char', bd=0, padx=8, pady=5, undo=True,
                            highlightbackground=RULE, highlightcolor=BLUE, highlightthickness=1,
                            font=('Consolas', 10), fg=INK, insertbackground=INK)
        self.text.pack(fill='both', expand=True, pady=(7,4))
        foot = tk.Frame(box,bg='white')
        foot.pack(fill='x')
        self.remove = button(foot, '移除附件', self.detach, small=True)
        self.filemsg = label(foot, '', 9, fg=MUTED, anchor='w', width=1)
        self.filemsg.pack(side='left', fill='x', expand=True)
        self.widgets = [self.title,self.pref,self.add,self.remove,self.text]
        self.file_label()
        self.text.bind('<<Modified>>', self.changed)
        self.prefix.trace_add('write', lambda *_: self.edited())
        self.name.trace_add('write', lambda *_: self.edited())

    def changed(self, _event):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            self.edited()

    def file_label(self):
        if self.files:
            head = Path(self.files[0]).name
            self.filemsg.config(text=f'{len(self.files)} 个附件   {head[:30]}' + (' …' if len(head)>30 or len(self.files)>1 else ''), fg=BLUE)
            self.remove.pack(side='right')
        else:
            self.filemsg.config(text='粘贴原文或添加本题附件，前缀可留空', fg=MUTED)
            self.remove.pack_forget()

    def choose(self):
        files = filedialog.askopenfilenames(title=f'选择第 {self.number} 题附件，可多选')
        if not files:
            return
        incoming = list(dict.fromkeys(self.files + list(files)))
        if len(incoming) > 8:
            messagebox.showwarning('附件过多','每题最多 8 个附件。')
            return
        self.files = incoming
        self.file_label()
        self.edited()

    def detach(self):
        self.files = []
        self.file_label()
        self.edited()

    def job(self):
        s = self.text.get('1.0','end-1c')
        if self.files or s.strip():
            return {'id':self.name.get().strip() or f'Q{self.number}', 'files':self.files[:],
                    'text':s, 'prefix':self.prefix.get().strip()}

    def fill(self, job):
        self.name.set(job.get('id', f'Q{self.number}'))
        self.prefix.set(job.get('prefix',''))
        self.text.delete('1.0','end')
        self.text.insert('1.0',job.get('text',''))
        self.text.edit_reset()
        self.text.edit_modified(False)
        self.files = [str(DEMO.parent/f) for f in job.get('files',[])]
        self.file_label()


class Desk:
    def __init__(self, root):
        self.root = root
        root.title('CTF Sprint  |  离线训练工作台')
        root.configure(bg=BG)
        root.minsize(850, 610)
        root.geometry(f'{min(1080,root.winfo_screenwidth()-45)}x{min(795,root.winfo_screenheight()-82)}')
        self.queue = queue.Queue()
        self.busy, self.report, self.rows, self.count = False, None, [], 0
        self.hints = tk.BooleanVar()
        self.replay = tk.BooleanVar()
        head = tk.Frame(root, bg=INK, padx=22, pady=13)
        head.pack(fill='x')
        label(head, 'CTF Sprint', 18, True, 'white').pack(side='left')
        label(head, '  /   离线训练工作台', 11, fg='#9ed7ef').pack(side='left')
        self.clear = button(head,'清空',lambda: self.replace(False),small=True)
        self.clear.pack(side='right')
        self.demo = button(head,'载入四道练习',lambda: self.replace(True),small=True)
        self.demo.pack(side='right',padx=10)
        shell = tk.Frame(root,bg=BG,padx=20,pady=10)
        shell.pack(fill='both', expand=True)
        shell.grid_columnconfigure(0, weight=1)
        shell.grid_rowconfigure(0, weight=1)
        shell.grid_rowconfigure(3, weight=2)
        cards = tk.Frame(shell, bg=BG)
        cards.grid(row=0,column=0,sticky='nsew')
        for i in range(2):
            cards.grid_columnconfigure(i,weight=1,uniform='cols')
            cards.grid_rowconfigure(i,weight=1,uniform='rows')
        self.cards = [Card(cards, i, self.invalidate) for i in range(4)]
        bar = tk.Frame(shell,bg=BG)
        bar.grid(row=1,column=0,sticky='ew',pady=7)
        self.go = button(bar,'开始并行分析',self.start,primary=True)
        self.go.pack(side='left',padx=(0,12))
        self.options = []
        for s,var,cmd in [('只看提示',self.hints,self.render),('复跑核对',self.replay,self.invalidate)]:
            cb = tk.Checkbutton(bar,text=s,variable=var,bg=BG,activebackground=BG,fg=INK,
                                font=(FONT,10),command=cmd)
            cb.pack(side='left',padx=5)
            self.options.append(cb)
        self.status = label(bar,'已就绪  ·  最多 4 题并行',10,True,BLUE)
        self.status.pack(side='right')
        tools = tk.Frame(shell,bg='white',padx=12,pady=6)
        tools.grid(row=2,column=0,sticky='ew')
        label(tools,'结果与证据',10,True).pack(side='left')
        label(tools,'   本地候选，未向平台提交',9,fg=MUTED).pack(side='left')
        self.save_btn = button(tools,'保存 JSON',self.save,small=True)
        self.save_btn.pack(side='right')
        self.copy_btn = button(tools,'复制候选',self.copy,small=True)
        self.copy_btn.pack(side='right',padx=8)
        log = tk.Frame(shell,bg=INK)
        log.grid(row=3,column=0,sticky='nsew')
        scrollbar = tk.Scrollbar(log)
        scrollbar.pack(side='right',fill='y')
        self.log = tk.Text(log,height=6,bg='#10253b',fg='#dae6f3',font=('Consolas',10),
                           relief='flat',highlightthickness=0,padx=14,pady=10,wrap='char',
                           selectbackground='#326996',yscrollcommand=scrollbar.set)
        self.log.pack(fill='both',expand=True)
        scrollbar.config(command=self.log.yview)
        for name,col in [('success','#7ce7c3'),('note','#f4cd88'),('detail','#a7c3dd')]:
            self.log.tag_configure(name,foreground=col)
        self.controls = [self.go,self.clear,self.demo]+self.options+[w for c in self.cards for w in c.widgets]
        self.render()
        root.bind('<Control-Return>',lambda _: self.start())
        root.after(40,self.poll)

    def render(self):
        self.log.configure(state='normal')
        self.log.delete('1.0','end')
        if not self.rows:
            msg = '分析中，各题完成后在这里显示。' if self.busy else '每格放一道题。可按 Ctrl + Enter 开始，或先载入四道练习。\n支持可逆编码、ZIP、PNG / BMP、WAV 和离线明文抓包。'
            self.log.insert('end',msg,'detail')
        for row in self.rows:
            lines = describe(row,self.hints.get()).splitlines()
            color = 'success' if row['status']=='candidate' else 'note'
            self.log.insert('end',lines[0]+'\n',color)
            for s in lines[1:]:
                self.log.insert('end',s+'\n','detail' if '偏移' in s or '注意' in s else ())
            self.log.insert('end','\n')
        if self.busy:
            self.log.see('end')
        self.log.configure(state='disabled')
        self.copy_btn.config(state='normal' if not self.hints.get() and any(r['hits'] for r in self.rows) else 'disabled')
        self.save_btn.config(state='normal' if self.report and not self.hints.get() else 'disabled')

    def invalidate(self):
        if not self.busy and (self.rows or self.report):
            self.rows, self.report = [], None
            self.status.config(text='输入已修改  ·  请重新分析')
            self.render()

    def replace(self,demo):
        if any(c.job() for c in self.cards) and not messagebox.askyesno('替换输入','将替换四格内容，原始文件不受影响。继续吗？'):
            return
        jobs = load_batch(DEMO.read_bytes()) if demo else [{} for _ in self.cards]
        for card,job in zip(self.cards,jobs):
            card.fill(job)
        self.invalidate()
        self.status.config(text='练习已载入  ·  点击开始' if demo else '已就绪  ·  最多 4 题并行')

    def start(self):
        if self.busy:
            return
        try:
            jobs = validate([j for c in self.cards if (j:=c.job())])
        except ValueError as exc:
            messagebox.showinfo('核对题目',str(exc))
            return
        self.busy, self.rows, self.report, self.count = True, [], None, len(jobs)
        self.status.config(text=f'分析中    0 / {self.count}')
        for w in self.controls:
            w.config(state='disabled')
        self.render()
        threading.Thread(target=self.work,args=(jobs,self.replay.get()),daemon=True).start()

    def work(self,jobs,replay):
        try:
            report = run(jobs, replay=replay, on_result=lambda r:self.queue.put(('result',r)))
            self.queue.put(('done',report))
        except Exception as exc:
            self.queue.put(('error',type(exc).__name__))

    def poll(self):
        while not self.queue.empty():
            event,r = self.queue.get()
            if event == 'result':
                self.rows.append(r)
                self.status.config(text=f'已返回    {len(self.rows)} / {self.count}')
            else:
                self.busy = False
                for w in self.controls:
                    w.config(state='normal')
                if event == 'done':
                    self.report, self.rows = r, r['results']
                    self.status.config(text=f"已完成 {len(self.rows)} 题   ·   {r['elapsed_ms']:.0f} ms")
                else:
                    self.status.config(text='运行异常  ·  '+r)
            self.render()
        self.root.after(40,self.poll)

    def copy(self):
        values = []
        for r in self.rows:
            for hit in r['hits']:
                tag = ' [待复核]' if r['status']=='review' else ''
                values.append(f"{r['id']}{tag}  {hit['value']}")
        if values and not self.hints.get():
            self.root.clipboard_clear()
            self.root.clipboard_append('\n'.join(values))
            self.status.config(text=f'已复制 {len(values)} 条候选')

    def save(self):
        if not self.report or self.hints.get():
            return
        name = filedialog.asksaveasfilename(title='保存含候选与证据的本地结果',defaultextension='.json',
                                            filetypes=[('JSON','*.json')],initialfile='ctf-results.json')
        if name:
            try:
                p = Path(name).resolve()
                if p.suffix.lower() != '.json' or any(p == Path(f).resolve() for c in self.cards for f in c.files):
                    raise ValueError('请使用新的 JSON 文件名，保留输入附件。')
                with p.open('x',encoding='utf-8') as out:
                    json.dump(self.report,out,ensure_ascii=False,indent=2)
                self.status.config(text='结果已保存')
            except FileExistsError:
                messagebox.showerror('未覆盖已有文件','请使用新的文件名。')
            except (OSError,ValueError) as exc:
                messagebox.showerror('保存失败',str(exc))


def launch():
    root = tk.Tk()
    Desk(root)
    root.mainloop()
