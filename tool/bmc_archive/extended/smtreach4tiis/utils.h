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

#ifndef UTILS_H
#define UTILS_H

#include <cstdlib>
#include <string>
#include <fstream>
#include "auxtypes.h"

using std::string, std::ifstream;

int ileCyfr(unsigned long long a);

int ileBitow(unsigned long long a);

int sign(int value);

bool readLine(ifstream& inFile, string& line, int* lineNr = nullptr);

void showSet(NumSet const& rs, string const& msg);

string setToStrings(NumSet const& rs, string const& msg);

bool isInteger(const string &str);

void *frobnicate (void *s, size_t n);

template <typename Type>
bool consecutive(set<Type> const& a_set)
{
    if (a_set.size() <= 1) {
        return true;
    }
    Type min = *a_set.begin();
    Type max = *a_set.rbegin();
    size_t length = static_cast<size_t>(max - min + 1);
    return length == a_set.size();
}

template <typename Type>
Type min(set<Type> const& a_set)
{
    return *a_set.begin();
}

template <typename Type>
Type max(set<Type> const& a_set)
{
    return *a_set.rbegin();
}

#endif

