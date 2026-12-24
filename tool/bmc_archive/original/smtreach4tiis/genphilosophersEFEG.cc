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
int getleft(int j);
int getright(int j);
int putright(int j);
int putleft(int j);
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
    f << "end" << endl;
    f.close();
}

void genPhilosopher(ofstream& f, int n, int j)
{
    f << "# Philosopher nr " << j << endl;
    f << "automaton" << endl;
    for (int i = 0; i < 4; ++i) {
        f << endl << "location " << i << endl;
        f << "end" << endl;
    }
    f << endl << "transition " << 0 << " " << 1
      << " " << getleft(j) << endl;
    f << "end" << endl;
    f << endl << "transition " << 1 << " " << 2
      << " " << getright(j) << endl;
    f << "end" << endl;
    f << endl << "transition " << 2 << " " << 3
      << " " << putright(j) << endl;
    f << "end" << endl;
    f << endl << "transition " << 3 << " " << 4
      << " " << putleft(j) << endl;
    f << "end" << endl;
    f << endl << "valuation" << endl;
    f << "1 " << j << endl;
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
        f << endl << "transition " << "0 1 " << getleft(j) << endl;
        f << "end" << endl;
        f << endl << "transition " << "0 1 " << getright(j + 1) << endl;
        f << "end" << endl;
    } else {
        f << endl << "transition " << "0 1 " << getleft(n) << endl;
        f << "end" << endl;
        f << endl << "transition " << "0 1 " << getright(1) << endl;
        f << "end" << endl;
    }
    if (j < n) {
        f << endl << "transition " << "1 0 " << putleft(j) << endl;
        f << "end" << endl;
        f << endl << "transition " << "1 0 " << putright(j + 1) << endl;
        f << "end" << endl;
    } else {
        f << endl << "transition " << "1 0 " << putleft(n) << endl;
        f << "end" << endl;
        f << endl << "transition " << "1 0 " << putright(1) << endl;
        f << "end" << endl;
    }
    f << endl << "valuation" << endl;
    f << "end" << endl;
    f << endl << "end" << endl << endl;
}

int getleft(int j)
{
    return (4 * (j - 1) + 1);
}

int getright(int j)
{
    return 4 * (j - 1) + 2;
}

int putright(int j)
{
    return 4 * (j - 1) + 3;
}

int putleft(int j)
{
    return 4 * (j - 1) + 4;
}

void genFormula(int n)
{
    ostringstream oss;
    oss << "mep" << n << ".in";
    char fileName[32];
    strcpy(fileName, oss.str().c_str());
    ofstream f(fileName);
    for (int i = 1; i <= n; ++i) {
        f << "p-";
        f << i;
        f << "EGEF";
    }
    for (int i = 1; i < n; ++i) {
        f << "&";
    }
    f << endl << "end" << endl;
    f.close();
}

