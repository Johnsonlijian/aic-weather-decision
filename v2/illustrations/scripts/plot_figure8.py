"""Draw actual attempts on joint B and the two-sample cost contrasts."""
import argparse,os
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib as mpl
mpl.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D
from journal_figures import ink,blue,red,gray,grid,one,interval,periods
os.environ.setdefault('SOURCE_DATE_EPOCH','1797033600')

def draw(d,dirs):
    t=pd.read_csv(d/'interruption_trace.csv')
    c=pd.read_csv(d/'interruption_window.csv')
    v=pd.read_csv(d/'interruption_paths.csv')
    z=v[(v.station==251)&(v.epoch_start_hours==493020)].set_index('rule')
    assert len(z)==3 and (z.left==0).all()
    fig=plt.figure(figsize=(7,3.12))
    a=fig.add_axes([.193,.294,.411,.478])
    b=fig.add_axes([.681,.294,.289,.478])
    fig.text(.012,.932,'(a) Joint B at station 251',weight='bold',size=10)
    fig.text(.647,.932,'(b) Cost per package',weight='bold',size=10)
    a.set(xlim=(21.5,28.5),ylim=(-.5,2.5))
    a.axis('off')
    for m in range(22,29):
        a.text(m,2.65,str(m),size=8.9,ha='center',va='bottom')
    a.text(21.3,2.65,'Shift',ha='right',va='bottom',color=gray,size=8.8)
    for j,(key,lab) in enumerate([('honor','Honor'),('revise','Full task'),('current','Current shift')]):
        q=t[t.rule.eq(key)].set_index('shift').loc[22:28]
        assert sum(q.fee)==(j>0)
        a.text(21.3,2-j,lab,ha='right',va='center',fontsize=9.0)
        for m,w in q.iterrows():
            hue,face,txt=({'worked':('white',blue,'+'),'failed':(red,'#F8E7DE','×'),'idle':(gray,'#ECF0F2','–')}[w.outcome] if w.task in [0,7] else (ink,'white',''))
            a.add_patch(Rectangle((m-.458,2-j-.38),.916,.76,fc=face,lw=.5,ec='#A1B0B8' if txt else 'none'))
            a.text(m,2-j,txt,color=hue,ha='center',va='center',size=12,weight='bold')
            if w.fee:
                a.plot(m,2-j,marker='s',mfc='none',ms=19.5,mec=ink,mew=1.3)
    a.text(.35,-.235,'+  Progress      ×  Failed attempt      –  Idle',transform=a.transAxes,ha='center',size=8.6)
    fig.text(.337,.046,'Dark border = fee charged      Blank = joint finished',fontsize=8.5,ha='center',color=gray)
    b.set(xlim=(-.82,1.12),ylim=(-.5,2.5),xticks=[-.5,0,.5,1],yticks=[])
    b.grid(axis='x',lw=.6,color=grid)
    b.axvline(0,color=gray,lw=1)
    b.spines['left'].set_visible(False)
    b.text(.48,1.05,'Difference from honor (L)',ha='center',va='bottom',transform=b.transAxes,size=8.7)
    b.text(0,2,'Reference',size=8.4,bbox=dict(facecolor='white',ec='none',pad=1),ha='center',va='center',color=gray)
    for i,rule in enumerate(['revise','current']):
        for k,(lab,p,m,col,ls) in enumerate(periods):
            e=one(c,period=p,policy=rule,reference='honor')
            arr=v[v.split.eq(p)].pivot(index=['station','epoch_start_hours'],columns='rule',values='cents')
            np.testing.assert_allclose(e['mean'],(arr[rule]-arr.honor).mean()/100,atol=1e-10)
            assert -.82<e.lo<=e['mean']<=e.hi<1.12
            interval(b,1-i+.169*(-1)**k,e['mean'],e.lo,e.hi,col,m)
    for q in [1.5,.5]:
        fig.add_artist(Line2D([.018,.972],[.294+(.5+q)/3*.478]*2,linewidth=.6,color=grid,zorder=0))
    fig.legend(handles=[Line2D([],[],color=col,marker=m,ms=4,ls='-',lw=1,label=lab+' test') for lab,p,m,col,ls in periods],ncol=2,loc='lower right',bbox_to_anchor=(.99,.022),fontsize=8.5,handlelength=1.15,columnspacing=1.15)
    for dest in dirs:
        dest.mkdir(parents=True,exist_ok=True)
        for ext in ('pdf','svg','png'):
            fig.savefig(dest/('Figure_8.'+ext),facecolor='white',dpi=360)
    plt.close(fig)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--data',type=Path,required=True)
    p.add_argument('--out',type=Path,nargs='+',required=True)
    args=p.parse_args()
    draw(args.data,args.out)

