/**************************************************************************
 *                                                                        *
 *  This file is a part of BMC4EMTL,                                      *
 *  a program of Bounded Model Checking for EMTL.                        *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#include <cstdlib>
#include <iostream>
#include <iomanip>
#include <vector>
#include <fstream>
#include <string>
#include <sstream>
#include <cmath>
#include "auxtypes.h"
#include "boolform.h"

using namespace std;

int getLCK(const string& fileName);
int satisfiable(const string& fileName);
int reconstructWitness(const string& fileName);

int n;
int* locLen;
int totalLocBitLen, k, LL;

int main(int argc, char *argv[])
{
    if (argc != 2) {
        cerr << "Usage: " << argv[0] << " NetworkName\n";
        return 1;
    }
    int result = getLCK(argv[1]);
    if (result != 0) {
        cerr << "Błąd w funkcji getLCK\n";
        return result;
    }
    result = satisfiable(argv[1]);
    if (result == 1) {
        result = reconstructWitness(argv[1]);
    } else if (result == 0) {
        cerr << "Instancja niespełnialna" << endl;
    } else if (result == -1) {
        cerr << "Spełnialność nieokreślona\n";
    }
    delete [] locLen;
    return result;
}

int getLCK(const string& fileNameBase)
{
    string fileName = fileNameBase + ".lck";
    const char* fName = fileName.c_str();
    ifstream inFile(fName);
    if (!inFile) {
        return 1;
    }
    inFile >> n;    // ilosc komponentow
    totalLocBitLen = 0;
    locLen = new int[n];
    for (int i = 0; i < n; ++i) {
        int nb;
        inFile >> nb;  // ilosc bitow dla lokacji w kolejnym komponencie
        locLen[i] = nb;
        totalLocBitLen += nb;
    }
    inFile >> LL >> k;
    inFile.close();
    return 0;
}

int satisfiable(const string& fileNameBase)
{
    string fileName = fileNameBase + ".out";
    const char* fName = fileName.c_str();
    ifstream inFile(fName);
    if (!inFile) {
        cerr << "Nie można otworzyć pliku\n";
        exit(EXIT_FAILURE);
    }
    string line;
    unsigned pos;
    do {
        getline(inFile, line);
        pos = line.find("s ");
    } while (pos != 0);
    inFile.close();
    pos = line.find("UNSAT");
    if (pos < line.length()) {
        return 0;
    }
    pos = line.find("SAT");
    if (pos < line.length()) {
        return 1;
    }
    return -1;
}

int reconstructWitness(const string& fileNameBase)
{
    vector< unsigned > loc(n);
    string fileName = fileNameBase + ".out";
    const char* fName = fileName.c_str();
    ifstream inFile(fName);
    if (!inFile) {
        cerr << "Nie można otworzyć pliku\n";
        exit(EXIT_FAILURE);
    }
    unsigned pos;
    string s;
    do {
        getline(inFile, s);
        pos = s.find("v ");
    } while (pos >= s.length());
    inFile.close();
    cerr << "Odczytuję wartościowanie\n";
    istringstream iss(s);
    string pom;
    iss >> pom;
    vector< int > rsat;
    int b;
    do {
        iss >> b;
        rsat.push_back(b);
    } while (b != 0);
    // cerr << "Wczytano " << rsat.size() << " wartości zmiennych\n";
    vector< int > sat(rsat.size());
    for (unsigned j = 0; j < rsat.size(); ++j) {
        int index = rsat[j];
        if (rsat[j] < 0) {
            index = -index;
        }
        sat[index] = rsat[j];
    }
    /*
    for (unsigned j = 0; j < sat.size(); ++j) {
      cout << sat[j] << " ";
    }
    */
    cout << "Instance is satisfiable\n";
    cout << "Number of components: " << n << endl;
    cout << "Number of paths: " << LL << endl;
    cout << "Length of the path: " << k << endl;
    unsigned curr = 0;
    for (int pathNr = 0; pathNr < LL; ++pathNr) {
        int depth = 0;
        cout << "Path number: " << pathNr << endl;
        for (int i = 0; i <= k; ++i) {
            // lokacje
            for (int j = 0; j < n; ++j) {
                loc[j] = 0;
                int p = 1;
                // czytanie bitow lokacji dla j-tego komponentu
                for (int l = 1; l <= locLen[j]; ++l) {
                    int b;
                    do {
                        b = sat[++curr];
                    } while (b == 0);
                    // cerr << "b == " << b << endl;
                    b = (b > 0 ? 1 : 0);
                    loc[j] += b * p;
                    p *= 2;
                }
            }
            cout << setw(2) << depth++ << ": <";
            for (int j = 0; j < n; ++j) {
                cout << loc[j];
                if (j < n - 1) {
                    cout << ",";
                } else {
                    cout << ">";
                }
            }
            cout << endl;
        }
    }
    return 0;
}

