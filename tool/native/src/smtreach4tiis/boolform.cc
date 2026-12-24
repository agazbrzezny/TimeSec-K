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
#include "boolform.h"
#include "target.h"
// #include "getcopyright.h"

using std::cout, std::endl;

BoolForm::BoolForm(bool b)
    : bf(b ? "true" : "false")
{
}

BoolForm::BoolForm(string const& str)
    : bf(str)
{
}

BoolForm::BoolForm(string&& str)
    : bf(std::move(str))
{
}

string const& BoolForm::getBf() const
{
    return bf;
}

bool BoolForm::isTrue() const
{
    return (bf == string("true"));
}

bool BoolForm::isFalse() const
{
    return (bf == string("false"));
}

void BoolForm::show() const
{
    if (isFalse()) {
        cout << "F";
    } else if (isTrue()) {
        cout << "T";
    } else {
        cout << bf << endl;
    }
}

bool operator==(const BoolForm& f, const BoolForm& g)
{
    return (f.bf == g.bf);
}

BoolForm operator not(const BoolForm& f)
{
    if (f.isFalse()) return BoolForm(true);
    if (f.isTrue())  return BoolForm(false);
    string s;
    s.reserve(6 + f.bf.size() + 1);
    s = "(not ";
    s += f.bf;
    s += ')';
    return BoolForm(std::move(s));
}

BoolForm operator or (const BoolForm& f, const BoolForm& g)
{
    if (f.isTrue() || g.isTrue()) return BoolForm(true);
    if (f.isFalse()) return g;
    if (g.isFalse()) return f;
    string s;
    if (f.bf.starts_with("(or ")) {
        // Spłaszczanie: (or a b) or c → (or a b c)
        s.reserve(f.bf.size() + 1 + g.bf.size() + 1);
        s.assign(f.bf, 0, f.bf.size() - 1);
        s += ' ';
        s += g.bf;
        s += ')';
    } else {
        s.reserve(5 + f.bf.size() + 1 + g.bf.size() + 1);
        s = "(or ";
        s += f.bf;
        s += ' ';
        s += g.bf;
        s += ')';
    }
    return BoolForm(std::move(s));
}

BoolForm Or(const vector<BoolForm>& v, bool nested)
{
    if (v.empty()) return BoolForm(false);
    if (v.size() == 1) return v[0];
    for (const auto& f : v) {
        if (f.isTrue()) return BoolForm(true);
    }
    string s;
    if (nested) {
        s.reserve(v[0].bf.size() + v[1].bf.size() + 8);
        s = "(or ";
        s += v[0].bf;
        s += ' ';
        s += v[1].bf;
        s += ')';
        for (size_t j = 2; j < v.size(); ++j) {
            string tmp;
            tmp.reserve(5 + s.size() + v[j].bf.size() + 1);
            tmp = "(or ";
            tmp += s;
            tmp += v[j].bf;
            tmp += ')';
            s = std::move(tmp);
        }
    } else {
        size_t total = 5; // "(or "
        for (const auto& f : v) total += f.bf.size() + 1;
        s.reserve(total);
        s = "(or ";
        s += v[0].bf;
        for (size_t j = 1; j < v.size(); ++j) {
            s += ' ';
            s += v[j].bf;
        }
        s += ')';
    }
    return BoolForm(std::move(s));
}

BoolForm operator and (const BoolForm& f, const BoolForm& g)
{
    if (f.isFalse() || g.isFalse()) return BoolForm(false);
    if (f.isTrue()) return g;
    if (g.isTrue()) return f;
    string s;
    if (f.bf.starts_with("(and ")) {
        // Spłaszczanie: (and a b) and c → (and a b c)
        s.reserve(f.bf.size() + 1 + g.bf.size() + 1);
        s.assign(f.bf, 0, f.bf.size() - 1);
        s += ' ';
        s += g.bf;
        s += ')';
    } else {
        s.reserve(6 + f.bf.size() + 1 + g.bf.size() + 1);
        s = "(and ";
        s += f.bf;
        s += ' ';
        s += g.bf;
        s += ')';
    }
    return BoolForm(std::move(s));
}

BoolForm And(const vector<BoolForm>& v, bool nested)
{
    if (v.empty()) return BoolForm(true);
    if (v.size() == 1) return v[0];
    for (const auto& f : v) {
        if (f.isFalse()) return BoolForm(false);
    }
    string s;
    if (nested) {
        s.reserve(v[0].bf.size() + v[1].bf.size() + 8);
        s = "(and ";
        s += v[0].bf;
        s += ' ';
        s += v[1].bf;
        s += ')';
        for (size_t j = 2; j < v.size(); ++j) {
            string tmp;
            tmp.reserve(6 + s.size() + v[j].bf.size() + 1);
            tmp = "(and ";
            tmp += s;
            tmp += v[j].bf;
            tmp += ')';
            s = std::move(tmp);
        }
    } else {
        size_t total = 6; // "(and "
        for (const auto& f : v) total += f.bf.size() + 1;
        s.reserve(total);
        s = "(and ";
        s += v[0].bf;
        for (size_t j = 1; j < v.size(); ++j) {
            s += ' ';
            s += v[j].bf;
        }
        s += ')';
    }
    return BoolForm(std::move(s));
}

BoolForm Imp(const BoolForm& f, const BoolForm& g)
{
    if (f.isFalse() || g.isTrue()) return BoolForm(true);
    if (f.isTrue()) return g;
    string s;
    s.reserve(5 + f.bf.size() + 1 + g.bf.size() + 1);
    s = "(=> ";
    s += f.bf;
    s += ' ';
    s += g.bf;
    s += ')';
    return BoolForm(std::move(s));
}

BoolForm Equ(const BoolForm& f, const BoolForm& g)
{
    string s;
    s.reserve(4 + f.bf.size() + 1 + g.bf.size() + 1);
    s = "(= ";
    s += f.bf;
    s += ' ';
    s += g.bf;
    s += ')';
    return BoolForm(std::move(s));
}

