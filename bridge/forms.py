"""Use existing event and cabinet controls in their native contexts."""
import re
from . import config
from .engine import and_, atom, emit, state, model
from .actions import eq, local, combo
from .event_identity import CATEGORIES, matches, queue_expr

def pending(tag,y,m,target=None,*,flag=None):
    """The monthly survey lists every row. A review opens only its current category and slot."""
    body=''
    gate=local(tag,y,m)
    if target and (target['seat']!=tag or target['category'] not in CATEGORIES):
        raise ValueError('wrong event queue')
    for cat in (target['category'],) if target else CATEGORIES:
        src=f"AccessPlayer.GetEventsByCategory('{cat}')"
        intentional=and_(gate,matches(target)) if target else gate
        calls=[emit(tag+"|pending|",queue_expr(cat))]
        if flag:
            # Install the panel inert. Only the live queue row may arm it, once per dispatch.
            intentional=and_(intentional,eq('TimeKeeper.GetCurrentDate.GetString',target['date_label']),
                             f"EqualTo_int32(GetDataModelSize({src}),'(int32){target['count']}')",
                             f'Not(GetVariableSystem.Exists({atom(flag)}))')
            if 'tick' in target:
                intentional=and_(intentional,eq('ToString_int32(TimeKeeper.GetTickOfDay)',target['tick']))
            calls.append(f"GetVariableSystem.Set({atom(flag)},'armed')")
        calls.append("PopupManager.OpenEvent(Event.AccessSelf)")
        body+=model(src,state('events_'+cat,intentional,calls,.10))
    return body

def event_panel(tag,y,m,selected=None,*,target=None,flag=None):
    source=(config.GAME/'gui/eventwindow.gui').read_text('utf-8-sig')
    marker=re.search(r'datamodel\s*=\s*"\[EventWindow.GetOptions\]"\s*spacing\s*=\s*5\s*item\s*=\s*\{\s*container\s*=\s*\{',source)
    if not marker: raise RuntimeError("Event panel version changed")
    gate=and_(local(tag,y,m),'EventOption.IsEnabled')
    if target:
        if target['seat']!=tag or target['category'] not in CATEGORIES:raise ValueError('wrong event window')
        gate=and_(gate,matches(target,window=True))
    val=combo('Event.GetKey',"'|'",'ToString_int32(PdxGuiWidget.GetIndexInDataModel)',"'|'",'EventOption.GetText')
    hint=combo('Event.GetKey',"'|'",'ToString_int32(PdxGuiWidget.GetIndexInDataModel)',"'|'","EventOption.GetDesc","'__AS_END__'")
    payload=state("list_events",gate,[emit(tag+'|event|',val),emit(tag+'|option_help|',hint)],.18)
    if selected is not None:
        key,index=selected
        if not re.fullmatch(r'[a-zA-Z0-9_]+\.[0-9]+',key) or type(index)!=int or not 0<=index<=32:
            raise ValueError("invalid event")
        if not flag or not target or target['id']!=key:raise ValueError('missing live event binding')
        cond=and_(gate,f"GetVariableSystem.HasValue({atom(flag)},'armed')",
                  f"EqualTo_int32(PdxGuiWidget.GetIndexInDataModel,'(int32){index}')")
        # Consume before Select changes the live queue and the next window can become active.
        payload+=state("pick_event",cond,[f"GetVariableSystem.Set({atom(flag)},'spent')",
                                          emit(tag+'|select|','Event.GetKey'),'EventOption.Select'],0)
    return {"eventwindow.gui":source[:marker.end()]+'\n'+payload+source[marker.end():]}

def govt(bridge,tag,y,m,index=None,execute=False,expected=None):
    """Preview all three options in one panel visit, or confirm exactly one matching preview."""
    if index is not None and (type(index)!=int or index not in range(3)): raise ValueError("government option")
    if execute and index is None:raise ValueError('missing government selection')
    file="politics_panel_reform_government.gui"
    base=(config.GAME/'gui'/file).read_text('utf-8-sig')
    marker='datacontext = "[PoliticsPanel.AccessReformGovernment]"'
    if base.count(marker)!=1: raise RuntimeError("Political panel version changed")
    pre=local(tag,y,m)
    tab="InformationPanelBar.IsPanelTabOpen('politics','interest_groups')"
    g=and_(pre,tab,'ReformGovernment.GetCountry.IsLocalPlayer')
    part=state('reset',g,["ReformGovernment.Reset"],.10)
    effect=combo('ToString_int32(ReformGovernment.GetPredictedLegitimacy)',"'|'",
        'ToString_int64(ReformGovernment.GetPredictedRadicalsDelta)',"'|'",
        'ToString_int64(ReformGovernment.GetPredictedLoyalistsDelta)')
    selections=range(3) if index is None else [index]
    for seq,slot in enumerate(selections):
        label=tag+'|gov'+str(slot)+'|'
        choice=f"'(int32){slot}'"
        part+=state('choose'+str(slot),and_(g,"ReformGovernment.OptionIndexIsValid("+choice+")"),
            ["ReformGovernment.SelectOptionIndex("+choice+")"],.34+.62*seq)
        sel=and_(g,"ReformGovernment.OptionIndexIsSelected("+choice+")")
        ok=and_(sel,'ReformGovernment.HasMadeAnyChanges','IsValid(ReformGovernment.Confirm)',
                'Not(ShouldAskConfirmation(ReformGovernment.Confirm))')
        part+=state('preview'+str(slot),ok,[emit(label,effect)],.18)
        part+=model('ReformGovernment.GetAllStagedInterestGroups',state('staged'+str(slot),ok,
                    [emit(tag+'|cabinet'+str(slot)+'|','InterestGroup.GetNameNoFormatting')],.20))
        if execute:
            if expected is not None:
                ok=and_(ok,
                    *[eq(name,str(v)) for name,v in zip(('ToString_int32(ReformGovernment.GetPredictedLegitimacy)',
                        'ToString_int64(ReformGovernment.GetPredictedRadicalsDelta)',
                        'ToString_int64(ReformGovernment.GetPredictedLoyalistsDelta)'),expected,strict=True)])
            part+=state("submit",ok,[emit(tag+'|gov_submit|',atom(str(slot))),'Execute(ReformGovernment.Confirm)'],.42)
    panel=base.replace(marker,marker+'\n'+part,1)
    start=state("govopen",pre,["InformationPanelBar.OpenPanelTabDontToggle('politics','interest_groups')"],.08)
    close_at=1.16+.62*(len(selections)-1)
    close=state("govclose",and_(pre,tab),['InformationPanelBar.ClosePanel'],close_at)
    return bridge.run(start+close,pre,close_at+.60,panels={file:panel})
