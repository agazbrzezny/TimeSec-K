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

#ifndef GLOBACT_H
#define GLOBACT_H

#include <vector>
#include "auxtypes.h"
#include "boolform.h"
#include "action.h"

using std::vector;

size_t globActLen(LensInBits const& actLens);

class GlobAct
{
    friend bool operator==(const GlobAct&, const GlobAct&);
    friend BoolForm equal(const GlobAct&, const GlobAct&);
public:
    GlobAct(int n, int pathNr, int depth);
    GlobAct(GlobAct const&) = default;
    ~GlobAct() = default;

    size_t size() const
    {
        return action.size();
    }

    const Action& operator[](int k) const
    {
        return action[static_cast<size_t>(k)];
    }
    BoolForm allZero() const;
    void show() const;
    BoolForm bef(int, int) const;

private:
    int pathNr;
    int depth;
    vector<Action> action;
};

#endif

