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
    if (argc < 5) {
        cerr << "Usage: " << argv[0] << " name k0 k nrProc\n";
        return 1;
    }
    name = argv[1];
    int k0 = atoi(argv[2]), k = atoi(argv[3]);
    int n = atoi(argv[4]);
    miniSmtTimeTotal = miniSmtMemoryTotal = 0.0;
    bmcTimeTotal = bmcMemoryTotal = 0.0;
    for (int j = k0; j <=k ; j += 2) {
        getBMCinfo(j);
        getSMTinfo(j);
    }
    cout << fixed << showpoint << setprecision(2);
    cout << setw(4) << n;
    cout << setw(4) << k;
    cout << setw(10) << bmcTimeTotal;
    cout << setw(10) << bmcMemoryTotal;
    cout << setw(10) << miniSmtTimeTotal;
    cout << setw(10) << miniSmtMemoryTotal;
    cout << setw(10) << bmcTimeTotal + miniSmtTimeTotal;
    cout << setw(10) << max(bmcMemoryTotal, miniSmtMemoryTotal);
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

