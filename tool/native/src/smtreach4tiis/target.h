/**************************************************************************
 *                                                                        *
 *  This file is a part of BMC4EMTL,                                      *
 *  a program of Bounded Model Checking for EMTL.                         *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#include <iostream>

#undef DEBUG
#undef DEBUG_NFAPARSER
#undef DEBUG_NETMODEL
#undef DEBUG_TRANSL_PROP_VARS
#undef DEBUG_TRANSL
#undef DEBUG_EFOGRAMMAR
#undef DEBUG_EFOFORM

#define LINENUM cerr << __FILE__ << " (function " << __func__ << "), line " << __LINE__ << endl;
