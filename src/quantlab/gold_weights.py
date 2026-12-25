"""Long-only allocations estimated using only returns before the fill."""
import numpy as np


def allocate(history, method):
    x = np.asarray(history,dtype=float)
    if x.ndim!=2 or not 1<=len(x)<=50 or x.shape[1]!=63 or not np.isfinite(x).all() or (x<=-1).any():
        raise ValueError("Risk weights need 1–50 listings with 63 prior strict returns each.")
    x = x-x.mean(axis=1,keepdims=True)
    cov = (x@x.T)/62
    variance = np.diag(cov)
    if np.any(variance<=1e-20):
        raise ValueError("Zero variance in risk window")
    weights = 1/np.sqrt(variance)
    if method=="risk_parity":
        # Shrink toward the diagonal, then solve equal contributions by cyclic updates.
        cov = .9*cov+.1*np.diag(variance)
        for _ in range(1000):
            for i,a in enumerate(variance):
                b = cov[i]@weights-a*weights[i]
                d = np.hypot(b,2*np.sqrt(a))
                weights[i] = 2/(d+b) if b>=0 else (d-b)/(2*a)
            if np.max(np.abs(weights*(cov@weights)-1))<1e-9:
                break
        else:
            raise ValueError("Risk parity failed to converge")
    elif method!="inverse_volatility":
        raise ValueError("Unknown risk method")
    return (weights/weights.sum()).tolist()


def risk_orders(db, selected, fills, method):
    weights={}
    for k in fills:
        ids=[item[0] for item in selected[k]]
        if not ids:
            continue
        if len(ids)>50:
            raise ValueError("For risk weights, choose a basket of at most 50 tickers.")
        history=dict(db.execute("""select id,list(ret order by i) from tape where i between ? and ?
                and id in (select unnest(?)) group by id having count(distinct i)=63""",[k-63,k-1,ids]).fetchall())
        if set(ids)!=history.keys():
            raise ValueError("Incomplete trailing risk window")
        w=allocate([history[i] for i in ids],method)
        weights[k]=dict(zip(map(str,ids),w,strict=True))
    return weights
