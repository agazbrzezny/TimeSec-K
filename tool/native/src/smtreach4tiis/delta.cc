/**************************************************************************
*                                                                         *
 *  This file is a part of SMT4ECTLS,                                     *
 *  a program for Bounded Model Checking of ECTLS.                        *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 *************************************************************************/

#include <cassert>
//#include <iostream>
//#include <stack>
#include "delta.h"
#include "variables.h"

using namespace std;

Delta::Delta(int pathNr, int depth) : pathNr(pathNr), depth(depth)
{
}

BoolForm Delta::zero() const
{
    string s = "(= " + Variables::getVar("t", pathNr, depth) + " 0.0)";
    return BoolForm(s);
}

BoolForm Delta::lt(int value) const
{
    string s = "(< " + Variables::getVar("t", pathNr, depth) + " " + to_string(value) + ")";
    return BoolForm(s);
}

BoolForm Delta::gt(int value) const
{
    string s = "(> " + Variables::getVar("t", pathNr, depth) + " " + to_string(value) + ")";
    return BoolForm(s);
}

BoolForm Delta::ge(int value) const
{
    string s = "(>= " + Variables::getVar("t", pathNr, depth) + " " + to_string(value) + ")";
    return BoolForm(s);
}

int Delta::getPathNr() const
{
    return pathNr;
}

int Delta::getDepth() const
{
    return depth;
}


