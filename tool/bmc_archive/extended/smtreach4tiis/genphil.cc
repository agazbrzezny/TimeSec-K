/* Author: Andrzej Zbrzezny (c) 2006 */
/* Released under the terms of the license contained in the file LICENSE */

#include <sstream>
#include <iostream>
#include <fstream>
#include <cstring>

using namespace std;

void genNetwork(int n);
void genPhilosopher(ofstream& f, int n, int j);
void genFork(ofstream& f, int n, int j);
void genLackey(ofstream& f, int n);
int waitlackey(int j);
int signallackey(int n, int j);
int getleft(int n, int j);
int getright(int n, int j);
int putright(int n, int j);
int putleft(int n, int j);
void genFormula(int n);

int main(int argc, char* argv[])
{
    if (argc != 2) {
        cerr << "Usage : genphilosophers nrOfComponents\n";
        return 1;
    }
    int n = atoi(argv[1]); // ilo¶æ filozofów
    genNetwork(n);
    genFormula(n);
}

void genNetwork(int n)
{
    ostringstream oss;
    oss << "phil" << n << ".in";
    char fileName[32];
    strcpy(fileName, oss.str().c_str());
    ofstream f(fileName);
    f << "network" << endl << endl;
    for (int j = 1; j <= n; ++j) {
        genPhilosopher(f, n, j);
    }
    for (int j = 1; j <= n; ++j) {
        genFork(f, n, j);
    }
    genLackey(f, n);
    f << "end" << endl;
    f.close();
}

void genPhilosopher(ofstream& f, int n, int j)
{
    f << "# Philosopher nr " << j << endl;
    f << "automaton" << endl;
    for (int i = 0; i < 6; ++i) {
        if (i == 0) {
            f << "\n# Thinkig";
        }
        if (i == 1) {
            f << "\n# Waiting for the left fork";
        }
        if (i == 2) {
            f << "\n# Waiting for the right fork";
        }
        if (i == 3) {
            f << "\n# Eating";
        }
        if (i == 4) {
            f << "\n# Right fork released";
        }
        if (i == 5) {
            f << "\n# Left fork released";
        }
        f << endl << "location " << i << endl;
        f << "end" << endl;
    }
    f << endl << "transition " << 0 << " " << 1
      << " " << waitlackey(j) << endl;
    f << "end" << endl;
    f << endl << "transition " << 1 << " " << 2
      << " " << getleft(n, j) << endl;
    f << "end" << endl;
    f << endl << "transition " << 2 << " " << 3
      << " " << getright(n, j) << endl;
    f << "end" << endl;
    f << endl << "transition " << 3 << " " << 4
      << " " << putright(n, j) << endl;
    f << "end" << endl;
    f << endl << "transition " << 4 << " " << 5
      << " " << putleft(n, j) << endl;
    f << "end" << endl;
    f << endl << "transition " << 5 << " " << 0
      << " " << signallackey(n, j) << endl;
    f << "end" << endl;
    f << endl << "valuation" << endl;
    for (int i = 0; i < 6; ++i) {
        f << i << " " << (6 * (j - 1)) + i + 1 << endl;
    }
    f << "end" << endl;
    f << endl << "end" << endl << endl;
}

void genFork(ofstream& f, int n, int j)
{
    f << "# Fork nr " << j << endl;
    f << "automaton" << endl;
    f << endl << "location 0" << endl;
    f << "end" << endl;
    f << endl << "location 1" << endl;
    f << "end" << endl;
    if (j < n) {
        f << endl << "transition " << "0 1 " << getleft(n, j) << endl;
        f << "end" << endl;
        f << endl << "transition " << "0 1 " << getright(n, j + 1) << endl;
        f << "end" << endl;
    } else {
        f << endl << "transition " << "0 1 " << getleft(n, n) << endl;
        f << "end" << endl;
        f << endl << "transition " << "0 1 " << getright(n, 1) << endl;
        f << "end" << endl;
    }
    if (j < n) {
        f << endl << "transition " << "1 0 " << putleft(n, j) << endl;
        f << "end" << endl;
        f << endl << "transition " << "1 0 " << putright(n, j + 1) << endl;
        f << "end" << endl;
    } else {
        f << endl << "transition " << "1 0 " << putleft(n, n) << endl;
        f << "end" << endl;
        f << endl << "transition " << "1 0 " << putright(n, 1) << endl;
        f << "end" << endl;
    }
    f << endl << "valuation" << endl;
    f << "end" << endl;
    f << endl << "end" << endl << endl;
}

void genLackey(ofstream& f, int n)
{
    f << "# Lackey" << endl;
    f << "automaton" << endl;
    for (int j = 0; j < n; ++j) {
        f << "\n# " << j << " philosophers in the dining-room";
        f << endl << "location " << j << endl;
        f << "end" << endl;
    }
    for (int j = 0; j < n - 1; ++j) {
        for (int k = 1; k <= n; ++k) {
            f << endl << "transition " << j << " " << j + 1
              << " " << waitlackey(k) << endl;
            f << "end" << endl;
        }
    }
    for (int j = 0; j < n - 1; ++j) {
        for (int k = 1; k <= n; ++k) {
            f << endl << "transition " << j + 1 << " " << j
              << " " << signallackey(n, k) << endl;
            f << "end" << endl;
        }
    }
    f << endl << "valuation" << endl;
    f << "end" << endl;
    f << endl << "end" << endl << endl;
}

int getleft(int n, int j)
{
    return (2 * n + 4 * (j - 1) + 1);
}

int getright(int n, int j)
{
    return (2 * n + 4 * (j - 1) + 2);
}

int putright(int n, int j)
{
    return (2 * n + 4 * (j - 1) + 3);
}

int putleft(int n, int j)
{
    return (2 * n + 4 * (j - 1) + 4);
}

int waitlackey(int j)
{
    return j;
}

int signallackey(int n, int j)
{
    return n + j;
}

void genFormula(int n)
{
    ostringstream oss;
    oss << "mep" << n << ".in";
    char fileName[32];
    strcpy(fileName, oss.str().c_str());
    ofstream f(fileName);
    for (int j = 0; j < n; ++j) {
        f << "p";
        f << (6 * j) + 3;
        f << "p-";
        f << (6 * j) + 4;
        f << "EG&EF";
    }
    for (int j = 1; j < n; ++j) {
        f << "&";
    }
    f << endl << "end" << endl;
    f.close();
}

