"""End-to-end UI smoke test with the shipped demo. No clipboard or file export."""
import json
from pathlib import Path
import sys
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'ctf-sprint'/'scripts'))
from desk import Desk

root = tk.Tk()
app = Desk(root)
if '--window' not in sys.argv:
    root.withdraw()
root.update()
app.demo.invoke()
root.update()
assert len([c.job() for c in app.cards if c.job()]) == 4
app.options[0].invoke()
app.go.invoke()
end = time.monotonic()+20
while time.monotonic()<end and app.busy:
    root.update()
    time.sleep(.02)
root.update()
assert app.report, app.status.cget('text')
answers = json.loads((ROOT/'tests'/'answers.json').read_text(encoding='utf8'))
assert not any(a in app.log.get('1.0','end') for a in answers)
assert str(app.copy_btn.cget('state'))=='disabled'
assert str(app.save_btn.cget('state'))=='disabled'
app.options[0].invoke()
root.update()
assert all(a in app.log.get('1.0','end') for a in answers), app.log.get('1.0','end')
assert str(app.copy_btn.cget('state'))=='normal'
print('4/4, hint/reveal OK,',app.status.cget('text'))
if '--window' in sys.argv:
    from PIL import ImageGrab
    for c in app.cards:
        print('card size, text, title',c.box.winfo_width(),c.box.winfo_height(),c.text.winfo_height(),c.title.winfo_width())
    print('log',app.log.winfo_width(),app.log.winfo_height(),app.log.yview())
    window = int(root.wm_frame(),16)
    time.sleep(.2)
    root.update()
    ImageGrab.grab(window=window).save(ROOT/'tests'/'desk_preview.png')
app.cards[0].text.insert('end','x')
root.update()
assert not app.report and not app.rows and not any(a in app.log.get('1.0','end') for a in answers)
print('edit invalidation OK')
root.destroy()
