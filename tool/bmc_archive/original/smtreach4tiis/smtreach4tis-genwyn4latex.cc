#include <iostream>
#include <iomanip>
#include <cstdlib>
#include <cstring>
#include <sstream>
#include <fstream>

using namespace std;

void getBMCinfo(int k);
void getSMTinfo(int k);

double bmcTimeTotal, bmcMemoryTotal;
double miniSmtTimeTotal, miniSmtMemoryTotal;

string name;

int main(int argc, char* argv[])
{
    if (argc < 6) {
        cerr << "Usage: " << argv[0] << " name k0 k LL nrProc\n";
        return 1;
    }
    name = argv[1];
    int k0 = atoi(argv[2]), k = atoi(argv[3]), LL = atoi(argv[4]);
    int n = atoi(argv[5]);
    miniSmtTimeTotal = miniSmtMemoryTotal = 0.0;
    bmcTimeTotal = bmcMemoryTotal = 0.0;
    for (int j = k0; j <=k ; ++j) {
        getBMCinfo(j);
        getSMTinfo(j);
    }
    cout << fixed << showpoint << setprecision(2);
    cout << "dense  &  ";
    cout << n << "  &  ";
    cout << k << "  &  ";
    // cout << setw(4) << LL << " & ";
    cout << bmcTimeTotal << "  &  ";
    cout << bmcMemoryTotal << "  &  ";
    cout << miniSmtTimeTotal << "  &  ";
    cout << miniSmtMemoryTotal << "  &  ";
    cout << bmcTimeTotal + miniSmtTimeTotal << "  &  ";
    cout << max(bmcMemoryTotal, miniSmtMemoryTotal) << " \\\\ \\hline\\hline";
    cout << endl;
}

void readLastLine(ifstream& inFile, string& line)
{
    string s;
    while (getline(inFile, s)) {
        line = s;
    }
    // cerr << line << endl;
}

void getBMCinfo(int k)
{
    ostringstream oss;
    oss << name << "-bmc-k" << k;
    char fName[128];
    strcpy(fName, oss.str().c_str());
    strcat(fName, ".log");
    ifstream inFile(fName);
    if (!inFile) {
        cout << "Nie mogę otworzyć pliku " << fName << endl;
        return;
    }
    string line;
    readLastLine(inFile, line);
    inFile.close();
    istringstream iss(line);
    double userTime, sysTime, bmcTime;
    double bmcMemory;
    iss >> userTime >> sysTime >> bmcMemory;
    bmcMemory /= 1024.0;
    bmcTime = userTime + sysTime;
    bmcTimeTotal += bmcTime;
    bmcMemoryTotal = max(bmcMemory, bmcMemoryTotal);
}

void getSMTinfo(int k)
{
    ostringstream oss;
    oss << name << "-smt-k" << k;
    char fName[128];
    strcpy(fName, oss.str().c_str());
    strcat(fName, ".log");
    ifstream inFile(fName);
    if (!inFile) {
        cerr << "Nie mogę otworzyć pliku " << fName << endl;
        return;
    }
    string line;
    readLastLine(inFile, line);
    inFile.close();
    double miniSmtMemory;
    double userTime, sysTime, miniSmtTime;
    istringstream iss(line);
    iss >> userTime >> sysTime >> miniSmtMemory;
    miniSmtMemory /= 1024.0;
    miniSmtTime = userTime + sysTime;
    miniSmtTimeTotal += miniSmtTime;
    miniSmtMemoryTotal = max(miniSmtMemory, miniSmtMemoryTotal);
}

