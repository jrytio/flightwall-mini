#pragma once
#include "canvas.h"
#include "change.h"

bool panelStart();
void panelShow(Canvas& c, const Change* change = nullptr);     // sends the rows that changed
void panelLight(int percent);  // 0 to 100
