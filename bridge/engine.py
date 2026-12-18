"""Local single-player Victoria 3 transport. Only the referee imports this module."""
from __future__ import annotations
import json
import os
import re
import time
from contextlib import ExitStack
from datetime import datetime

from . import config
from .config import TAGS

BASE = 'And(And(IsInGame,InDebugMode),And(Not(GameHasMultiplePlayers),Not(IsIronmanEnabled)))'
PLAYER = f'And({BASE},And(Not(IsObserver),GetPlayer.IsValid))'
PAUSED = f'And({PLAYER},TimeKeeper.IsPaused)'
IDLE = 'widget = { name = astra_lab size = { 1 1 } visible = no }\n'
WIDGET = 'gui/astra.gui'
CORE_PANELS = ('eventwindow.gui', 'politics_panel_reform_government.gui')
PANELS = (*CORE_PANELS, 'map_list_panel.gui', 'map_markers.gui', 'transport_planner.gui',
          'popups.gui', 'treaty_draft_panel.gui', 'companies_panel.gui', 'add_wargoal_panel.gui',
          'ingame_hud.gui', 'notifications.gui', 'diplomatic_overview.gui',
          'right_click_menu.gui', 'topfrontend.gui', 'panel_military.gui',
          'transfer_formation.gui', 'invasion_planner.gui')

def atom(s):
    """Literal values in GUI code: guard against script injection without dropping valid localized names."""
    if not isinstance(s, str) or not (1 <= len(s) <= 200) or re.search(r"['\\\[\]\x00-\x1f\x7f]", s):
        raise ValueError(f'Unsupported game label: {s!r}')
    return "'"+s+"'"

def actor(tag):
    if tag not in TAGS: raise ValueError("Unrecognized cabinet")
    return f"GetGlobalVariable('astra_{tag.lower()}').GetCountry"

def and_(*parts):
    x,*rest = parts
    for y in rest:
        x=f'And({x},{y})'
    return x

def valid(key):
    return f"GetScriptedGui('astra_{key}').IsValid(GuiScope.End)"

def execsg(key):
    return f"GetScriptedGui('astra_{key}').Execute(GuiScope.End)"

def at(y,m):
    return and_(valid('y'+str(y)),valid('m'+str(m)))

def console(cmd):
    return f"ExecuteConsoleCommandsForced('{cmd}')"

def emit(prefix, expr):
    return f"GetScriptedGui('astra_emit').Execute(GuiScope.AddScope('row',MakeScopeFlag(Concatenate('{prefix}',{expr}))).End)"

def state(label, guard, calls, delay=.06):
    if not re.fullmatch(r"[a-zA-Z0-9_]+",label): raise ValueError('Bad state name')
    lines='\n'.join(f'  on_finish = "[{x}]"' for x in calls)
    return f'\nstate = {{ name = {label}\n trigger_when = "[{guard}]"\n duration = {delay:.3f}\n{lines}\n}}\n'

def model(source,body):
    return ('\nflowcontainer = { datamodel = "['+source+']"\n'
            ' item = { widget = { size = { 1 1 }\n'+body+' } }\n}\n')

def context(ctx,body):
    return 'widget = { size = { 1 1 } datacontext = "['+ctx+']"\n'+body+' }\n'

def widget(body):
    return IDLE.replace('visible = no','visible = "[IsInGame]"\n'+body)

def update(path, text):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(text,encoding='utf-8-sig')
    # Windows can retain a read handle briefly while the game consumes a hot-reload.
    for retry in range(20):
        try:
            os.replace(temp,path)
            break
        except PermissionError:
            if retry==19:raise
            time.sleep(.05)

def setup():
    """Only call when the cabinet game is closed. No write to the Steam installation."""
    GAME, PROFILE, MOD, RUNS = config.GAME, config.PROFILE, config.MOD, config.RUNS
    PROFILE.mkdir(exist_ok=True)
    RUNS.mkdir(exist_ok=True)
    (PROFILE/'save games').mkdir(exist_ok=True)
    meta=MOD/'.metadata/metadata.json'
    meta.parent.mkdir(parents=True,exist_ok=True)
    meta.write_text(json.dumps(dict(name="Astra Cabinet",id="local.astra.cabinet",version="0.2.0",
        game_id="victoria3",supported_game_version="1.15.*",tags=["Utilities"],
        short_description="Local single-player referee",relationships=[],
        game_custom_data={"multiplayer_synchronized":True})),encoding="utf8")
    (PROFILE/'content_load.json').write_text(json.dumps(dict(enabledMods=[dict(path=MOD.as_posix())],
        enabledUGC=[],disabledDLC=[])),encoding="utf8")
    settings=PROFILE/'pdx_settings.json'
    if not settings.exists():
        settings.write_text(json.dumps({"Graphics":{"display_mode":"windowed","resolution":"1600x900","quality":"low"},
            "System":{"language":"l_simp_chinese"},"GUI":{"scale":"1","tools_gui_scale":"1"},
            "Audio":{"master_volume":"0.000000"}}),encoding='utf8')
    update(MOD/'gui/scripted_widgets/astra.txt','gui/astra.gui = astra_lab\n')
    update(MOD/WIDGET,IDLE)
    # Load a small set of read-only calendar predicates once, outside the turn loop.
    script = """astra_emit = {
 scope = none
 saved_scopes = { row }
 effect = { debug_log = "AS_ROW [SCOPE.GetFlagName('row')]" }
}
astra_init = {
 scope = none
 effect = {
"""
    for tag in TAGS:
        script+="  set_global_variable = { name = astra_"+tag.lower()+" value = c:"+tag+" }\n"
    script+=" }\n}\n"
    for kind,trigger,values in [('m','month',range(1,13)),('y','year',range(1836,1938))]:
        for v in values:
            script+=f"astra_{kind}{v} = {{ scope = none is_valid = {{ {trigger} = {v-1 if kind=='m' else v} }} }}\n"
    update(MOD/'common/scripted_guis/astra.txt',script)
    for filename in PANELS:
        if filename not in CORE_PANELS and not (GAME/'gui'/filename).is_file():
            continue
        # Local temporary patch targets, reset on launch. Never ship game files in the source package.
        dest=MOD/'gui'/filename
        update(dest,(GAME/'gui'/filename).read_text('utf-8-sig'))

def stamp():
    return datetime.now().strftime('%y%m%d%H%M%S%f')

def text(path):
    return path.read_text('utf-8-sig',errors='replace') if path.exists() else ''

def debug_window(log):
    """Read a consistent six-file window. GUI rows can precede BEGIN in the game's log."""
    files=[log]+[log.with_name(f'debug.{i}.log') for i in range(1,6)]
    def identity(path):
        try:
            s=path.stat()
        except FileNotFoundError:
            return None
        return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns
    try:
        before=[identity(p) for p in files]
        chunks=[p.read_bytes().removeprefix(b'\xef\xbb\xbf') for p,stat in zip(files,before) if stat is not None]
        after=[identity(p) for p in files]
    except (FileNotFoundError,PermissionError):
        return ''
    # Ordinary appends to the open file are harmless. A rename or truncation needs a fresh pass.
    if (before[1:]!=after[1:] or not before[0] or not after[0] or before[0][:2]!=after[0][:2]
            or after[0][2]<before[0][2]):
        return ''
    return b''.join(reversed(chunks)).decode('utf-8',errors='replace')

def extract_rows(current,needle):
    """Only marked tooltips may span lines. Never append another log entry to a seat."""
    rows=[]
    for piece in current.split(needle)[1:]:
        line=piece.split('\n',1)[0].rstrip('\r')
        field=re.match(r'^[A-Z0-9]{2,4}\|(option_help|desk_help)\|',line)
        if field:
            hint=piece.split('__AS_END__',1)
            if len(hint)!=2:continue
            if 'AS_ROW ' in hint[0] or re.search(r'[\r\n]\s*(?:\[\d{2}:\d{2}:\d{2}\]|[A-Z0-9]{2,4}\|)',hint[0]):continue
            if field[1]=='option_help':
                suffix='\n…（效果已截断）'
                line=hint[0] if len(hint[0])<=6000 else hint[0][:6000-len(suffix)]+suffix
            elif len(hint[0])<=6000:
                line=' '.join(hint[0].splitlines())
            elif line.startswith(('pol_delta|','pol_effect|'),field.end()):
                # Very long native law tags can hide a short policy change. Strip formatting after framing.
                from .journal_desk import plain
                line=plain(hint[0],6000)
            else:continue
        rows.append(line)
    return rows

class Bridge:
    def __init__(self, profile=None, mod=None):
        profile,mod=profile or config.PROFILE, mod or config.MOD
        self.profile, self.mod = profile,mod
        self.gui=mod/WIDGET
        self.log=profile/'logs/debug.log'
        self.hist=profile/'console_history.txt'
        self.save=profile/'save games/autosave.v3'
        self.audit=[]
        self.times=[]
        self.identity=None

    def write(self,body):
        update(self.gui,widget(body))

    def park(self):
        update(self.gui,IDLE)

    def halt(self):
        nonce=stamp()
        self.write(state('stop_'+nonce,and_(BASE,'Not(TimeKeeper.IsPaused)'),['TimeKeeper.TogglePause'],0))
        time.sleep(.75)

    def wait(self,nonce,timeout):
        t=time.monotonic()
        signal="help astra_"+nonce
        while time.monotonic()-t<timeout:
            if signal in text(self.hist).splitlines()[-30:]:
                return time.monotonic()-t
            time.sleep(.10)
        raise TimeoutError(f"No game acknowledgment {nonce}. Check game status and debug log.")

    def run(self,body,guard=PAUSED,delay=.52,timeout=6,report=True,panels=None):
        """A marker in the console history confirms dispatch, never game acceptance."""
        n=stamp()
        panels=panels or {}
        if any(name not in PANELS for name in panels):
            raise ValueError("unsupported game panel")
        originals={name:(config.GAME/'gui'/name).read_text('utf-8-sig') for name in panels}
        if self.identity:
            # Bind paused triggers as well as the batch acknowledgment, including panel callbacks.
            bound=and_(PAUSED,self.identity)
            guard=and_(guard,self.identity)
            body=body.replace(PAUSED,bound)
            panels={name:src.replace(PAUSED,bound) for name,src in panels.items()}
        start = state('start_'+n,guard,[emit("BEGIN|",atom(n))],.01) if report else ''
        # Console help is local. Printing a sufficiently long result flushes buffered game log lines.
        suffix=';help law;help research;help tax' if report else ''
        done=state('end_'+n,guard,[console('help astra_'+n+suffix)],delay)
        # A seat switch can reorder GUI animations. Give every row its own batch id.
        body=body.replace("MakeScopeFlag(Concatenate('",f"MakeScopeFlag(Concatenate('{n}|")
        with ExitStack() as restore:
            if panels:restore.callback(time.sleep,.25)
            for name,source in originals.items():
                restore.callback(update,self.mod/'gui'/name,source)
            restore.callback(self.park)
            for name,source in panels.items():
                # Source is built from this user's installed vanilla GUI, never an agent reply.
                update(self.mod/'gui'/name,source.replace("MakeScopeFlag(Concatenate('",f"MakeScopeFlag(Concatenate('{n}|"))
            if panels:time.sleep(.20)
            self.write(start+body+done)
            self.wait(n,timeout)
            if not report: return []
            needle='AS_ROW '+n+'|'
            for _ in range(20):
                current=debug_window(self.log)
                if 'AS_ROW BEGIN|'+n in current and 'Running console command: help astra_'+n in current:
                    rows=extract_rows(current,needle)
                    self.audit.extend(rows)
                    return rows
                time.sleep(.07)
            raise RuntimeError("The game did not produce a complete report")

    def init(self,year,month,disable=True):
        """Only select countries explicitly registered as agent participants."""
        if not 1836<=year<=1936 or not 1<=month<=12:raise ValueError("Unexpected date")
        starting=and_(PAUSED,at(year,month))
        calls=[execsg('init')]
        if disable: calls.append(console(';'.join('disable_ai '+t for t in TAGS)))
        self.run(state('register',starting,calls,.06),guard=starting,delay=.80,timeout=12,report=False)
        time.sleep(.25)
        rows=self.run(''.join(state('id_'+t,and_(PAUSED,actor(t)+'.IsValid'),
            [emit('ID|'+t+'|',actor(t)+'.GetIDString')],.08) for t in TAGS))
        ids={r.split('|')[1]:int(r.split('|')[2]) for r in rows if r.startswith("ID|")}
        if set(ids)!=set(TAGS) or len(set(ids.values()))!=len(TAGS):
            raise RuntimeError('Cabinet identities incomplete')
        return ids

    def select(self,tag,y,m):
        t0=time.monotonic()
        c=actor(tag)
        ready=and_(PAUSED,at(y,m),c+'.IsLocalPlayer')
        # A single seat never issues a tag command, even on an unexpected local player.
        body=''
        if len(TAGS)>1:
            body=config.plugin.switch(tag,y,m,c)
        self.run(body,ready,.36,7,False)
        self.times.append(('seat '+tag,round(time.monotonic()-t0,2)))

    def advance(self,y,m,timeout=36,*,watch=None):
        """Pause at the first tick of the next month. Abort separately on a missed signal."""
        stop_y,stop_m=(y+1,1) if m==12 else (y,m+1)
        n=stamp()
        start=and_(PAUSED,at(y,m))
        if self.identity:
            start=and_(start,self.identity)
        end=and_(BASE,'Not(TimeKeeper.IsPaused)',at(stop_y,stop_m))
        code=''
        if watch is not None:
            flag='astra_notice_'+n
            alarm=f"GetVariableSystem.Exists({atom(flag)})"
            start=and_(start,'Not('+alarm+')')
            # One pause trigger consumes the latch for all registered queues.
            interrupt=and_(BASE,at(y,m),alarm)
            code=watch(flag)
            if self.identity:
                interrupt=and_(interrupt,self.identity)
                changed=and_(BASE,at(y,m),'Not('+self.identity+')')
                code+=state('seat_brake_'+n,and_(changed,'Not(TimeKeeper.IsPaused)'),['TimeKeeper.TogglePause'],0)
                code+=state('seat_stop_'+n,and_(changed,'TimeKeeper.IsPaused'),
                            [console('help astra_seat_'+n+';help astra_'+n)],0)
            code+=state('brake_'+n,and_(interrupt,'Not(TimeKeeper.IsPaused)'),['TimeKeeper.TogglePause'],0)
            code+=state('notify_'+n,and_(interrupt,'TimeKeeper.IsPaused'),
                        [console('help astra_event_'+n+';help astra_'+n)],0)
        code+=state('go_'+n,start,["TimeKeeper.SetGameSpeed('(int32)4')",'TimeKeeper.TogglePause'],.27)
        code+=state('due_'+n,end,['TimeKeeper.TogglePause',console('help astra_'+n)],0)
        last=self.save.stat().st_mtime_ns if self.save.exists() else 0
        try:
            self.write(code)
            seconds=self.wait(n,timeout)
            if watch is not None and 'help astra_seat_'+n in text(self.hist).splitlines()[-30:]:
                raise ValueError("走时中席位或国家 ID 改变，已请求暂停。请核对隔离存档，勿沿用旧票")
            if watch is not None and 'help astra_event_'+n in text(self.hist).splitlines()[-30:]:
                self.park()
                self.run(state('clear_notice',PAUSED,[f"GetVariableSystem.Clear({atom(flag)})"],.04),
                         guard=and_(PAUSED,at(y,m)),delay=.29,report=False)
                self.times.append(('event_pause',round(seconds,2)))
                return None
            self.times.append(('advance',round(seconds,2)))
            for _ in range(35):
                if self.save.exists() and self.save.stat().st_mtime_ns>last:
                    stat=self.save.stat()
                    time.sleep(.22)
                    if self.save.exists() and stat.st_size==self.save.stat().st_size and stat.st_size>1000000:
                        with self.save.open('rb') as f: data=f.read(1000)
                        if re.search(rb'game_date='+str(stop_y).encode()+rb'\.'+str(stop_m).encode()+rb'\.1(?:\.\d+)?\s',data):
                            return self.save
                time.sleep(.15)
            raise RuntimeError('Time stopped but expected monthly text autosave missing')
        except BaseException:
            self.halt()
            raise
        finally:
            self.park()
