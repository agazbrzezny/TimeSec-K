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

#include <cstdlib>
#include <iostream>
#include <algorithm>
#include <regex>
#include "utils.h"

using std::cout, std::cerr, std::endl;
using std::to_string;
using std::regex, std::regex_match;

int ileCyfr(unsigned long long a)
{
    int ile = 1;
    while (a > 9) {
        ++ile;
        a /= 10;
    }
    return ile;
}

int ileBitow(unsigned long long a)
{
    int ile = 1;
    while (a > 1) {
        ++ile;
        a /= 2;
    }
    return ile;
}

int sign(int value)
{
    return value < 0 ? -1 : (value > 0 ? 1 : 0);
}

bool readLine(ifstream& inFile, string& line, int* lineNr)
{
    do {
        if (not getline(inFile, line)) {
            return false;
        }
        if (lineNr != nullptr) {
            ++*lineNr;
        }
        // Usuwanie znaków powrotu karetki (Windows \r\n) — O(n)
        line.erase(std::remove(line.begin(), line.end(), '\r'), line.end());
        // Zamiana tabulacji na spacje — O(n)
        std::replace(line.begin(), line.end(), '\t', ' ');
        // Usuwanie początkowych spacji — O(n) zamiast O(n²)
        {
            auto first = line.find_first_not_of(' ');
            if (first == string::npos) {
                line.clear();
            } else if (first > 0) {
                line.erase(0, first);
            }
        }
        // Usuwanie końcowych spacji — O(n)
        {
            auto last = line.find_last_not_of(' ');
            if (last != string::npos && last + 1 < line.size()) {
                line.erase(last + 1);
            }
        }
    } while (line.empty() || line[0] == '#');
    return true;
}

string trim_whitespace_surrounding(const string &s)
{
    const char whitespace[] {" \t\n"};
    const size_t first (s.find_first_not_of(whitespace));
    if (string::npos == first) { return {}; }
    const size_t last (s.find_last_not_of(whitespace));

    return s.substr(first, (last - first + 1));
}

NumSet create(int a, int b)
{
    NumSet result;
    for (int y = a; y < b; ++y) {
        result.insert(y);
    }
    return result;
}

void showSet(NumSet const& rs, string const& msg)
{
    cout << msg << ": { ";
    for (auto x : rs) {
        cout << x << " ";
    }
    cout << "}" << endl;
}

string setToStrings(NumSet const& rs, string const& msg)
{
    string s = msg + ": { ";
    for (auto x : rs) {
        s += to_string(x);
        s += " ";
    }
    s += " }";
    return s;
}

bool isInteger(const string& str)
{
    static const regex re("[0-9]+$");
    return regex_match(str, re);
}

void *frobnicate (void *s, size_t n)
{
  char *p = (char *) s;

  while (n-- > 0)
    *p++ ^= 42;

  return s;
}

