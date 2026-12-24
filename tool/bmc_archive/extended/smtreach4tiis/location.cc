/**************************************************************************
 *                                                                        *
 *  This file is a part of SMT4ECTLS,                                     *
 *  a program for Bounded Model Checking of ECTLS.                        *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#include <cassert>
#include <iostream>
#include <stack>
#include "location.h"
#include "target.h"
#include "variables.h"

using namespace std;

Location::Location(int pathNr, int depth, int compNr)
    : pathNr(pathNr), depth(depth), compNr(compNr)
{
}

BoolForm Location::equal(int locationNr) const
{
    string s = "(= " + Variables::getVar("w", pathNr, depth, compNr) + " " + to_string(locationNr) + ")";
    return BoolForm(s);
}

BoolForm equal(const Location& loc1, const Location& loc2)
{
    string s = "(= " + Variables::getVar("w", loc1.pathNr, loc1.depth, loc1.compNr) + " ";
    s = s + Variables::getVar("w", loc2.pathNr, loc2.depth, loc2.compNr) + ")";
    return BoolForm(s);
}

BoolForm equal(const Location& loc1, int val)
{
    string s = "(= " + Variables::getVar("w", loc1.pathNr, loc1.depth, loc1.compNr) + " ";
    s = s + to_string(val) + ")";
    return BoolForm(s);
}

