"""Read itemised terms from the recipient's own draft and its market, in one paused frame."""
from __future__ import annotations
from copy import deepcopy
from .engine import actor,atom,and_,context,emit,model,state,stamp
from .actions import local
from .staff import columns
from .treaty_desk import _live_gate,_label,_COST,_TERMS,_ACTION,_DRAFTS,_SUPPORTED,_SPECIAL,_reply_gate
from .config import GOODS
FIXED="FixedPointToInt(Multiply_CFixedPoint({},'(CFixedPoint)1000'))"
QUANTITY=FIXED.format('Article.GetQuantity')
INDEX='PdxGuiWidget.GetIndexInDataModel'

def checked_args(r):
    y,m,_=map(int,r['date'].split('.'))
    return (r['seat'],y,m,r['sender_id'],r['recipient_id'])

def goods_body(review):
    tag,y,m,sender,target=checked_args(review)
    gate,pair=_live_gate(tag,y,m,sender,target)
    guard=and_(pair,_reply_gate(review),"Article.HasType('goods_transfer')",'Article.GetGoods.IsValid')
    detail=columns('ToString_int32('+INDEX+')','Article.GetGoods.GetKey',
                   'Article.GetGoods.GetNameNoFormatting','ToString_int32('+QUANTITY+')')
    body=model(_DRAFTS,model(_TERMS,state('sample_terms',guard,[emit('item|',detail)],.12)))
    market=and_(gate,'Goods.HasMarketContext','Goods.GetMarket.IsSame(Country.GetCapital.GetMarket)')
    value=columns('Goods.GetKey',*['ToString_int32('+FIXED.format('Goods.GetMarket'+f)+')' for f in ('Price','BuyOrders','SellOrders')])
    body+=context('Country.GetCapital.GetMarket',model('Market.GetGoodsSortedByBalance',state('sample_price',market,[emit('price|',value)],.12)))
    return context(actor(tag),body)

def decode(r,rows):
    """Do not infer merchandise or quantity from the caption alone."""
    prices,items={},{}
    for row in rows:
        kind,key,*parts=row.split('|')
        if kind=='item':
            goods,name,amount=parts
            if not key.isdecimal() or int(key) in items or goods not in GOODS or not name:
                raise ValueError('unidentified treaty item')
            if not amount.isdecimal() or not 0<int(amount)<2**31:raise ValueError('invalid quantity')
            items[int(key)]=(goods,name,int(amount))
        elif kind=='price':
            if key in prices or len(parts)!=3:raise ValueError('nonunique market item')
            prices[key]=dict(zip(('price','buy_orders','sell_orders'),[int(v)/1000 for v in parts]))
        else:raise ValueError('unidentified row')
    terms=r['articles']
    required={i for i,a in enumerate(terms) if a['type']=='goods_transfer'}
    if required-items.keys():
        raise ValueError('missing treaty goods or quantity')
    for i,(key,name,raw) in items.items():
        if i>=len(terms) or terms[i]['type'] not in ('unknown','goods_transfer'):
            raise ValueError('unresolved or mismatched clause')
        a=terms[i]
        a.update(type='goods_transfer',goods=key,goods_name=name,quantity=raw/1000,
                 quantity_milli=raw)
        if key in prices:
            a['recipient_market']=prices[key]
        token='\x16'+key+'!'
        if token in a['effects']:
            a['effects']=a['effects'].replace(token,name)
        if token in r['effects']:
            r['effects']=r['effects'].replace(token,name)
    return r

def expand(b,r):
    if not r['review_only'] or set(r['review_only'])-{'unknown_article','unsupported_terms'}:return r
    if not r['articles'] or any(
        {a['source_id'],a['target_id']}!={r['sender_id'],r['recipient_id']} for a in r['articles']):return r
    if 'unknown_article' in r['review_only']:
        tag,y,m,*_=checked_args(r)
        rows=b.run(goods_body(r),local(tag,y,m),.9)
        r=decode(deepcopy(r),rows)
    r['review_only']=[b_item for b_item in r['review_only'] if b_item not in ('unknown_article','unsupported_terms')]
    if not r['review_only']:
        r['choices']=[k for k,v in r['checks'].items() if v['valid'] and not v['confirm']]
    return r

def compound_command(review,fresh,choice,*,preview=False):
    """One treaty executes once. Each indexed clause contributes one distinct, ephemeral UI check."""
    if (review!=fresh or choice not in _ACTION or choice not in fresh['choices'] or
        fresh['review_only'] or not fresh['articles']):
        raise ValueError('unverified response')
    tag,y,m,sender,receiver=checked_args(fresh)
    cover,pair=_live_gate(tag,y,m,sender,receiver)
    if fresh['checks'][choice]['confirm'] or not fresh['checks'][choice]['valid']:
        raise ValueError('not an actionable proposal')
    days,cost=fresh['binding_days'],fresh['influence_cost_milli']
    if any(type(v) is not int or not 0<=v<2**31 for v in (days,cost)):
        raise ValueError('invalid binding period or cost')
    cmd=_ACTION[choice]
    guard=and_(pair,f"EqualTo_string(TimeKeeper.GetCurrentDate.GetString,{_label(fresh['date_label'])})",
          _reply_gate(fresh),
          f"EqualTo_int32(GetDataModelSize({_TERMS}),'(int32){len(fresh['articles'])}')",
          f"EqualTo_string(Treaty.GetNameNoFormatting,{_label(fresh['title'])})",
          f"EqualTo_int32(Treaty.GetBindingDays,'(int32){days}')",
          f"EqualTo_int32({_COST},'(int32){cost}')",
          f'IsValid({cmd})',f'Not(ShouldAskConfirmation({cmd}))')
    nonce=stamp()
    clauses=''; armed=[];cleanup=[]
    for i,term in enumerate(fresh['articles']):
        name=term['type']
        a,z=term['source_id'],term['target_id']
        if {a,z}!={sender,receiver} or any(type(x) is not int for x in (a,z)):
            raise ValueError('unsupported clause')
        test=and_(pair,f"EqualTo_int32({INDEX},'(int32){i}')",
           f"EqualTo_string(Article.GetFirstOrSourceCountry.GetIDString,'{a}')",
           f"EqualTo_string(Article.GetSecondOrTargetCountry.GetIDString,'{z}')")
        if name in (*_SUPPORTED,*_SPECIAL):
            test=and_(test,f"Article.HasType('{name}')")
        else:
            test=and_(test,f"EqualTo_string(Article.GetNameNoFormatting,{atom(term['name'])})")
        if name=='goods_transfer':
            key,amount=term['goods'],term['quantity_milli']
            if type(amount) is not int or not 0<amount<2**31:raise ValueError('wrong item')
            test=and_(test,'Article.GetGoods.IsValid',f'EqualTo_string(Article.GetGoods.GetKey,{atom(key)})',
                      f"EqualTo_int32({QUANTITY},'(int32){amount}')")
        flag=atom('astra_term_'+nonce+'_'+str(i))
        clauses+=state('term_'+str(i),test,[f"GetVariableSystem.Set({flag},'ok')"],.05)
        armed.append(f'GetVariableSystem.Exists({flag})')
        cleanup.append(f'GetVariableSystem.Clear({flag})')
    calls=[emit(tag+('|treaty_preview|' if preview else '|treaty_dispatch|'),atom(choice))]
    if not preview:
        calls.append(f"Execute({cmd})" if choice=='accept' else f"PopupManager.ExecuteOrAskConfirmationIfNeeded({cmd})")
    submit=state('reply_transaction',and_(guard,*armed),calls,.07)
    return context(actor(tag),model(_DRAFTS,model(_TERMS,clauses)+submit)+state('release_flags',cover,cleanup,.56))
