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
#include "clockval.h"
#include "options.h"
#include "target.h"

using namespace std;

ClockVal::ClockVal(int nr_of_clocks, int pathNr, int depth) : pathNr(pathNr), depth(depth)
{
    for (int clockNr = 0; clockNr < nr_of_clocks; ++clockNr) {
        clocks.push_back(Clock(pathNr, depth, clockNr));
    }
}

const Clock& ClockVal::getClock(unsigned clockNr) const
{
    assert(clockNr < clocks.size());
    return clocks[clockNr];
}

size_t ClockVal::size() const
{
    return clocks.size();
}

Clock& ClockVal::operator[](int clockNr)
{
    return clocks[static_cast<size_t>(clockNr)];
}

const Clock& ClockVal::operator[](int clockNr) const
{
    return clocks[static_cast<size_t>(clockNr)];
}

BoolForm equal(const ClockVal& v1, const ClockVal& v2)
{
    assert(v1.size() == v2.size());
    size_t n = v1.size();
    vector<BoolForm> vec;
    for (size_t j = 0; j < n; ++j) {
        vec.push_back(equal(v1.clocks[j], v2.clocks[j]));
    }
    return And(vec);
}

BoolForm unchange(const ClockVal& v1, const ClockVal& v2, const NumSet& uc)
{
    assert(v1.size() == v2.size());
    vector<BoolForm> vec;
    for (int j : uc) {
        vec.push_back(equal(v2.clocks[static_cast<size_t>(j)], v1.clocks[static_cast<size_t>(j)]));
    }
    return And(vec);
}

BoolForm reset(const ClockVal& v1, const ClockVal& v2, const NumSet& rs)
{
    assert(v1.size() == v2.size());
    vector<BoolForm> vec;
    for (int j : rs) {
        vec.push_back(v2.clocks[static_cast<size_t>(j)].zero());
    }
    return And(vec);
}

BoolForm equivalent(const ClockVal& u1, const ClockVal& u2, int cmax)
{
    assert(u1.size() == u2.size());
    int nrOfClocks = static_cast<int>(u1.size());

    vector<BoolForm> vec;
    for (int j = 0; j < nrOfClocks; ++j) {
        auto jj = static_cast<size_t>(j);
        BoolForm a = (gt(u1.clocks[jj], cmax) and gt(u2.clocks[jj], cmax))
            or equal(u1[j].floor(), u2[j].floor());
        vec.push_back(a);
    }
    
    BoolForm g(true);
    for (int j = 0; j < nrOfClocks; ++j) {
        auto jj = static_cast<size_t>(j);
        BoolForm a = le(u1.clocks[jj], cmax) and le(u2.clocks[jj], cmax);
        g = g and (Imp(a, Equ(isZero(u1[j].frac()), isZero(u2[j].frac()))));
    }

    BoolForm h(true);
    // Niepotrzebne, gdy automat nie ma warunków diagonalnych?
    // Potrzebne! Baier, Katoen: str.
    for (int i = 0; i < nrOfClocks; ++i) {
        for (int j = i + 1; j < nrOfClocks; ++j) {
            auto jj = static_cast<size_t>(j);
            BoolForm a = le(u1.clocks[jj], cmax) and le(u2.clocks[jj], cmax);
            BoolForm h1(lessThan(u1[i].frac(), u1[j].frac()) and lessThan(u2[i].frac(), u2[j].frac()));
            BoolForm h2(equal(u1[i].frac(), u1[j].frac()) and equal(u2[i].frac(), u2[j].frac()));
            BoolForm h3(gt(u1[i].frac(), u1[j].frac()) and gt(u2[i].frac(), u2[j].frac()));
            h = h and (Imp(a,  h1 or h2 or h3));
        }
    }
    
    return (And(vec) and g and h);
}

BoolForm ClockVal::allZero() const
{
    vector<BoolForm> vec;
    for (size_t j = 0; j < clocks.size(); ++j) {
        vec.push_back(clocks[j].zero());
    }
    return And(vec);
}

BoolForm timePassage(const ClockVal& u1, const ClockVal& u2, const Delta& delta)
{
    assert(u1.size() == u2.size());
    int nrOfClocks = static_cast<int>(u1.size());

    BoolForm f;
    if (Options::weaklyMonotonic()) {
        // aby delta byla >= 0
        f = delta.ge(0);
    } else {
        // aby delta byla > 0
        f = delta.gt(0);
    }

    for (int j = 0; j < nrOfClocks; ++j) {
        auto jj = static_cast<size_t>(j);
        f = f and equal(u2.clocks[jj], delta, u1.clocks[jj]);
    }

    return f;
}

BoolForm timeTick(const ClockVal& u1, const ClockVal& u2, const Delta& delta)
{
    assert(u1.size() == u2.size());
    int nrOfClocks = static_cast<int>(u1.size());

    // aby delta byla > 0 oraz < 1
    BoolForm a = delta.gt(0) and delta.lt(1);

    for (int j = 0; j < nrOfClocks; ++j) {
        auto jj = static_cast<size_t>(j);
        a = a and equal(u2.clocks[jj], delta, u1.clocks[jj]);
    }

    // return a;

    /*
    // b - żaden zegar nie ma czesci ulamkowej rownej zero
    BoolForm b(true);
    for (int j = 0; j < nrOfClocks; ++j) {
        b = b and gt(u1[j].frac(), 0); 
    }
    
    // c - co najmniej jeden zegar ma czesc ulamkowa rowna zero
    BoolForm c(false);
    for (int j = 0; j < nrOfClocks; ++j) {
        c = c or equal(u2[j].frac(), 0); 
    }
    
    // return a and Imp(b, c);
    */
    
    // b - co najmniej jeden zegar ma czesc ulamkowa rowna zero
    BoolForm b(false);
    for (int j = 0; j < nrOfClocks; ++j) {
        b = b or equal(u1[j].frac(), 0); 
    }

    // Musi zachodzic, gdy b jest prawdziwa
    BoolForm c(true);
    for (int j = 0; j < nrOfClocks; ++j) {
        c = c and equal(u2[j].floor(), u1[j].floor());
    }

    // Musi zachodzic, gdy b jest falszywa
    BoolForm d(true);
    for (int j = 0; j < nrOfClocks; ++j) {
        BoolForm f(equal(u2[j].floor(), u1[j].floor()));
        BoolForm g(equal(u2[j].floor(), u1[j].floor() + 1));
        g = g and equal(u2[j].frac(), 0);
        d = d and (f or g);
    }

    // Żeby z regionu otwartego przejść do regionu zamkniętego
    BoolForm e(false);
    for (int j = 0; j < nrOfClocks; ++j) {
        e = e or equal(u2[j].floor(), u1[j].floor() + 1);
    }
    //*/

    BoolForm h = (b and c) or (not b and d and e);

    return a and h;
}

