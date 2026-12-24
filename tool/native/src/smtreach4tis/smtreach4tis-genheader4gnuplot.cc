#include <iostream>
#include <iomanip>
#include <cstdlib>
#include <cstring>
#include <sstream>
#include <fstream>

using namespace std;

void getCNFinfo(int k);
void getBMCinfo(int k);
void getSATinfo(int k);

double bmcTimeTotal, bmcMemoryTotal;
double miniSatTimeTotal, miniSatMemoryTotal;

string name;

int main(int argc, char* argv[])
{
  cout << fixed << showpoint << setprecision(2);
  cout << setw(4) << "#  L";
  cout << setw(4) << "k";
  cout << setw(10) << "bmcTime";
  cout << setw(10) << "bmcMem";
  cout << setw(10) << "smtTime";
  cout << setw(10) << "smtMem";
  cout << setw(10) << "bmcT+smtT";
  cout << setw(16) << "max(bmcM,smtM)";
  cout << endl;
}

