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

#include <iostream>
#include <cassert>
#include "arithexp.h"
#include "target.h"
#include "boolform.h"
#include <string>

using std::to_string;

ArithExp::ArithExp(const string& str)
{
    ae = str;
}

ArithExp::ArithExp(int num)
{
    ae = to_string(num);
}

string const& ArithExp::getAe() const
{
    return ae;
}

bool operator==(const ArithExp& f, const ArithExp& g)
{
    return (f.ae == g.ae);
}


BoolForm equal(const ArithExp& x, const ArithExp& y)
{
    string s = "(= " + x.ae + " " + y.ae + ")";
    return BoolForm(s);
}

BoolForm lessThan(const ArithExp& x, const ArithExp& y)
{
    string s = "(< " + x.ae + " " + y.ae + ")";
    return BoolForm(s);
}

BoolForm le(const ArithExp& x, const ArithExp& y)
{
    string s = "(<= " + x.ae + " " + y.ae + ")";
    return BoolForm(s);
}

BoolForm gt(const ArithExp& x, const ArithExp& y)
{
    string s = "(> " + x.ae + " " + y.ae + ")";
    return BoolForm(s);
}

BoolForm ge(const ArithExp& x, const ArithExp& y)
{
    string s = "(>= " + x.ae + " " + y.ae + ")";
    return BoolForm(s);
}

BoolForm gt(const ArithExp& x, unsigned y)
{
    string s = "(> " + x.ae + " " + to_string(y) + ")";
    return BoolForm(s);
}

BoolForm isZero(const ArithExp& x)
{
    return equal(x, 0);
}

BoolForm ge(const ArithExp& x, unsigned y)
{
    string s = "(>= " + x.ae + " " + to_string(y) + ")";
    return BoolForm(s);
}

BoolForm le(const ArithExp& x, unsigned y)
{
    string s = "(<= " + x.ae + " " + to_string(y) + ")";
    return BoolForm(s);
}

ArithExp operator+(const ArithExp& x, const ArithExp& y)
{
    if (y.ae == "0") {
        return x;
    }
    if (x.ae == "0") {
        return y;
    }
    string s;
    if (x.ae.substr(0, 3) == "(+ ") {
        s = x.ae.substr(0, x.ae.length() - 1) + " " + y.ae + ")";
    } else {
        s = "(+ " + x.ae + " " + y.ae + ")";
    }
    return ArithExp(s);
}

ArithExp operator+(const ArithExp& x, unsigned y)
{
    if (y == 0) {
        return x;
    }
    string s;
    if (x.ae.substr(0, 3) == "(+ ") {
        s = x.ae.substr(0, x.ae.length() - 1) + " " + to_string(y) + ")";
    } else {
        s = "(+ " + x.ae + " " + to_string(y) + ")";
    }
    return ArithExp(s);
}

ArithExp operator-(const ArithExp& x, const ArithExp& y)
{
    if (y.ae == "0") {
        return x;
    }
    string s = "(- " + x.ae + " " + y.ae + ")";
    return ArithExp(s);
}

BoolForm equal(const ArithExp& x, unsigned y)
{
    string s = "(= " + x.ae + " " + to_string(y) + ")";
    return BoolForm(s);
}

