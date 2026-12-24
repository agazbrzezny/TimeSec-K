#include <cstdlib>
#include <sstream>
#include <iostream>
#include <fstream>
#include <cstring>

using namespace std;

void genFormula(int n);

int main(int argc, char* argv[])
{
    if (argc != 2) {
        cerr << "Usage : genphilosophers nrOfComponents\n";
        return 1;
    }
    int n = atoi(argv[1]); // ilość filozofów
    genFormula(n);
}

void genFormula(int n)
{
    ostringstream oss;
    oss << "gef-" << n << ".ectls";
    char fileName[32];
    strcpy(fileName, oss.str().c_str());
    ofstream f(fileName);
    for (int i = 1; i < n; ++i) {
        f << "GEF~p" << i << " & ";
    }
    f << "GEF~p" << n;
    f << endl << "end" << endl;
    f.close();
}

