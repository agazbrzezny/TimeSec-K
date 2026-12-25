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
#include "action.h"
#include "variables.h"

using namespace std;

/*
BoolForm equal(const Action&, int action)
{
    string s = "(= " + Variables::getVar("a", pathNr, depth, compNr) + " " + to_string(action) + ")";
    return BoolForm(s);
}
*/

Action::Action(int pathNr, int depth, int compNr) : pathNr(pathNr), depth(depth), compNr(compNr)
{
}

BoolForm Action::emptyAction() const
{
    string s = "(= " + Variables::getVar("a", pathNr, depth, compNr) + " " + to_string(0) + ")";
    return BoolForm(s);
}

BoolForm Action::equal(int action) const
{
    string s = "(= " + Variables::getVar("a", pathNr, depth, compNr) + " " + to_string(action) + ")";
    return BoolForm(s);
}

BoolForm Action::zero() const
{
    string s = "(= " + Variables::getVar("a", pathNr, depth, compNr) + " 0)";
    return BoolForm(s);
}

BoolForm Action::nonzero() const
{
    string s = "(not (= " + Variables::getVar("a", pathNr, depth, compNr) + " 0))";
    return BoolForm(s);
}

BoolForm Action::nonEmptyAction() const
{
    return nonzero();
}

