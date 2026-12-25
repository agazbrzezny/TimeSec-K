/**************************************************************************
 *                                                                        *
 *  This file is a part of BMC4ELTLK,                                     *
 *  a program for Bounded Model Checking of ELTLK.                        *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#include <iostream>
#include <cassert>
#include "globact.h"
#include "target.h"

using namespace std;

GlobAct::GlobAct(int n, int pathNr, int depth): pathNr(pathNr), depth(depth)
{
    for (int j = 0; j < n; ++j) {
        action.push_back(Action(pathNr, depth, j));
    }
}

//BoolForm eq(const GlobAct& gl1, const GlobAct& gl2)
//{
//    assert(gl1.size() == gl2.size());
//    size_t n = gl1.size();
//    BoolForm f(true);
//
//    for (size_t j = 0; j < n; ++j) {
//        f = f and eq(gl1.action[j], gl2.action[j]);
//    }
//
//    return f;
//}

BoolForm GlobAct::bef(int compNr, int actionNr) const
{
    BoolForm f = action[static_cast<size_t>(compNr)].equal(actionNr);
    return f;
}

void GlobAct::show() const
{
    cerr << "(" << pathNr << ", " << depth << ")";
}

