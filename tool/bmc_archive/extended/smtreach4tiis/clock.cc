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
#include "clock.h"
#include "variables.h"
#include "target.h"

using namespace std;

Clock::Clock(int pathNr, int depth, int clockNr)
    : pathNr(pathNr), depth(depth), clockNr(clockNr)
{
}

BoolForm Clock::zero() const
{
    string s = "(= " + Variables::getVar("x", pathNr, depth, clockNr) + " " + to_string(0) + ")";
    return BoolForm(s);
}

ArithExp Clock::floor() const
{
    string s = "(to_int " + Variables::getVar("x", pathNr, depth, clockNr) + ")";
    return ArithExp(s);
}

ArithExp Clock::frac() const
{
    string s = Variables::getVar("x", pathNr, depth, clockNr);
    return ArithExp(s) - this->floor();
}

BoolForm equal(const Clock& clock1, const Clock& clock2)
{
    string s = "(= " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + Variables::getVar("x", clock2.pathNr, clock2.depth, clock2.clockNr) + ")";
    return BoolForm(s);
}

// clock1 + delta == clock2
BoolForm equal(const Clock& clock1, const Delta& delta, const Clock& clock2)
{
    string s = "(= " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + "(+ " + Variables::getVar("x", clock2.pathNr, clock2.depth, clock2.clockNr);
//    cout <<
    s = s + " " + Variables::getVar("t", delta.getPathNr(), delta.getDepth()) + "))";
    return BoolForm(s);
}

BoolForm equal(const Clock& clock1, int value)
{
    string s = "(= " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + to_string(value) + ")";
    return BoolForm(s);
}

BoolForm lt(const Clock& clock1, int value)
{
    string s = "(< " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + to_string(value) + ")";
    return BoolForm(s);
}

BoolForm le(const Clock& clock1, int value)
{
    string s = "(<= " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + to_string(value) + ")";
    return BoolForm(s);
}

BoolForm gt(const Clock& clock1, int value)
{
    string s = "(> " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + to_string(value) + ")";
    return BoolForm(s);
}

BoolForm ge(const Clock& clock1, int value)
{
    string s = "(>= " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + to_string(value) + ")";
    return BoolForm(s);
}

BoolForm equal(const Clock& clock1, const Clock& clock2, int value)
{
    string s = "(= " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + "(+ " + Variables::getVar("x", clock2.pathNr, clock2.depth, clock2.clockNr) + " ";
    s = s + to_string(value) + "))";
    return BoolForm(s);
}

BoolForm lt(const Clock& clock1, const Clock& clock2, int value)
{
    string s = "(< " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + "(+ " + Variables::getVar("x", clock2.pathNr, clock2.depth, clock2.clockNr) + " ";
    s = s + to_string(value) + "))";
    return BoolForm(s);
}

BoolForm le(const Clock& clock1, const Clock& clock2, int value)
{
    string s = "(<= " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + "(+ " + Variables::getVar("x", clock2.pathNr, clock2.depth, clock2.clockNr) + " ";
    s = s + to_string(value) + "))";
    return BoolForm(s);
}

BoolForm gt(const Clock& clock1, const Clock& clock2, int value)
{
    string s = "(> " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + "(+ " + Variables::getVar("x", clock2.pathNr, clock2.depth, clock2.clockNr) + " ";
    s = s + to_string(value) + "))";
    return BoolForm(s);
}

BoolForm ge(const Clock& clock1, const Clock& clock2, int value)
{
    string s = "(>= " + Variables::getVar("x", clock1.pathNr, clock1.depth, clock1.clockNr) + " ";
    s = s + "(+ " + Variables::getVar("x", clock2.pathNr, clock2.depth, clock2.clockNr) + " ";
    s = s + to_string(value) + "))";
    return BoolForm(s);
}

