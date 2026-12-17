# -*- coding: utf-8 -*-
# -*- coding: utf-8 -*-
# https://github.com/wurmen/DEA/tree/master/Functions/basic_DEA_data%26code
import numpy as np
from scipy.optimize import linprog
from itertools import islice
import csv
import pandas as pd
# TODO reading csv file including inputs and outputs for DMUs, transfered to 'dict' types for the DEA linear programs 
def csv2dict(dea_data, in_range, out_range, assign=False):
    
    f=open(dea_data)
    reader=csv.reader(f)
    DMU = []
    X,Y={},{}
    
    # All values in in_range should be greater than 0; otherwise, stop the function    
    if all(value > 0 for value in in_range):
        in_range[:]=[x-1 for x in in_range]
    else:
        print("Error: all values given in in_range should be greater than 0")
        
		# Return nothing to stop the function
        return 

    # Same as the in_range
    if all(value > 0 for value in out_range):
        out_range[:] = [y-1 for y in out_range]
    else:
        print("Error: all values given in out_range should be greater than 0")
		
		# Return nothing to stop the function
        return 

    for line in islice(reader,1,None):
        
        obs = line     
        key=obs[0]    # Remove line breaks '/n'

        DMU.append(key)  # Get DMU names
        
        # Create dictionaries
        try:
            if (assign==False): 
                
                # Give a range to get input and ouput data
                X[key]= [float(v) for v in obs[(in_range[0]):(in_range[1]+1)]] # List comprehension
                Y[key]= [float(v) for v in obs[(out_range[0]):(out_range[1]+1)]]
                
            elif (assign==True): 
                
                # Get specific lines as input and output data
                # X and Y are input and output of DMU separately
                X[key]= [float(v) for v in (list(obs[i] for i in in_range))] # List comprehension
                Y[key]= [float(v) for v in (list(obs[i] for i in out_range))]

        except ValueError :
            print("which means your data include string not number")
            
    return DMU, X, Y



# TODO reading csv file including inputs and outputs for DMUs if they are separated in different two files (one for inputs, another for outputs)
# then, transfered to 'dict' types for the DEA linear programs  
def csv2dict_sep(dea_data, vrange=[0,0], assign=False):
    
#    The input and output data are separated into different files
    f=open(dea_data)
    reader=csv.reader(f)
    DMU = []
    value={}
    
    vrange[:]=[v-1 for v in vrange]
    
    for line in islice(reader,1,None):
        obs = line 
        obs_len = len(obs)    
        key=obs[0]   #Get DMU names
        DMU.append(key)
        
        # Create dictionaries
        try:
            if (assign==False):
                value[key]= [float(v) for v in obs[1:(obs_len)]]
            elif (assign==True):
                # Get specific lines as input or output data
                value[key]= [float(v) for v in (list(obs[i] for i in vrange))]
        except IOError :
            print("which means your data include string not number")
            
    return DMU, value



# ----------------------------------------------------------------------
# DEA models solved as linear programs with SciPy's HiGHS solver
# (open source, no licence needed). Same formulations as the original
# Gurobi code: https://github.com/wurmen/DEA
# ----------------------------------------------------------------------

def _to_matrices(DMU, X, Y):
    Xm = np.array([X[k] for k in DMU], dtype=float)  # n x I
    Ym = np.array([Y[k] for k in DMU], dtype=float)  # n x O
    return Xm, Ym


def _solve(c, A_ub, b_ub, A_eq, b_eq, bounds, r):
    """Solve min c.x; return the objective, or NaN (with a message) if it fails."""
    res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                  bounds=bounds, method="highs")
    if res.status != 0:
        print("LP failed for DMU %s: %s" % (r, res.message))
        return np.nan
    return res.fun


def _primal(DMU, X, Y, orientation, vrs):
    """Multiplier (primal) form. Variables: [v (I), u (O), free term (VRS only)]."""
    Xm, Ym = _to_matrices(DMU, X, Y)
    n, I = Xm.shape
    O = Ym.shape[1]
    extra = 1 if vrs else 0
    bounds = [(0, None)] * (I + O) + [(-1000, None)] * extra
    efficiencies = []

    for idx, r in enumerate(DMU):
        if orientation == "input":
            # max u.Y_r - u0   s.t.  v.X_r = 1,  u.Y_k - v.X_k - u0 <= 0
            c = np.concatenate([np.zeros(I), -Ym[idx], [1.0] * extra])
            A_ub = np.hstack([-Xm, Ym, -np.ones((n, extra))])
            A_eq = np.concatenate([Xm[idx], np.zeros(O), [0.0] * extra])[None, :]
            obj = _solve(c, A_ub, np.zeros(n), A_eq, [1.0], bounds, r)
            eff = -obj
        else:
            # min v.X_r + v0   s.t.  u.Y_r = 1,  v.X_k - u.Y_k + v0 >= 0
            c = np.concatenate([Xm[idx], np.zeros(O), [1.0] * extra])
            A_ub = np.hstack([-Xm, Ym, -np.ones((n, extra))])
            A_eq = np.concatenate([np.zeros(I), Ym[idx], [0.0] * extra])[None, :]
            obj = _solve(c, A_ub, np.zeros(n), A_eq, [1.0], bounds, r)
            eff = 1 / obj
        efficiencies.append(eff)

    return pd.DataFrame({"DMU": DMU, "efficiency": efficiencies})


def _dual(DMU, X, Y, orientation, vrs):
    """Envelopment (dual) form. Variables: [lambda (n), theta]."""
    Xm, Ym = _to_matrices(DMU, X, Y)
    n, I = Xm.shape
    O = Ym.shape[1]
    bounds = [(0, None)] * n + [(-1000, None)]
    A_eq = np.concatenate([np.ones(n), [0.0]])[None, :] if vrs else None
    b_eq = [1.0] if vrs else None
    efficiencies = []

    for idx, r in enumerate(DMU):
        if orientation == "input":
            # min theta  s.t.  sum lambda_k X_ki <= theta X_ri,  sum lambda_k Y_kj >= Y_rj
            c = np.concatenate([np.zeros(n), [1.0]])
            A_ub = np.vstack([np.hstack([Xm.T, -Xm[idx][:, None]]),
                              np.hstack([-Ym.T, np.zeros((O, 1))])])
            b_ub = np.concatenate([np.zeros(I), -Ym[idx]])
            eff = _solve(c, A_ub, b_ub, A_eq, b_eq, bounds, r)
        else:
            # max theta  s.t.  sum lambda_k Y_kj >= theta Y_rj,  sum lambda_k X_ki <= X_ri
            c = np.concatenate([np.zeros(n), [-1.0]])
            A_ub = np.vstack([np.hstack([-Ym.T, Ym[idx][:, None]]),
                              np.hstack([Xm.T, np.zeros((I, 1))])])
            b_ub = np.concatenate([np.zeros(O), Xm[idx]])
            obj = _solve(c, A_ub, b_ub, A_eq, b_eq, bounds, r)
            eff = 1 / -obj
        efficiencies.append(eff)

    return pd.DataFrame({"DMU": DMU, "efficiency": efficiencies})


def CRS(DMU, X, Y, orientation, dual):
    """Constant returns to scale DEA. Returns a DataFrame with columns DMU, efficiency."""
    if dual:
        return _dual(DMU, X, Y, orientation, vrs=False)
    return _primal(DMU, X, Y, orientation, vrs=False)


def VRS(DMU, X, Y, orientation, dual):
    """Variable returns to scale DEA. Returns a DataFrame with columns DMU, efficiency."""
    if dual:
        return _dual(DMU, X, Y, orientation, vrs=True)
    return _primal(DMU, X, Y, orientation, vrs=True)
