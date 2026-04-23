% Vehicle parameters
prop_pitch=16; %inches
prop_pitch=prop_pitch*0.0254;

%thrust_force=(2*pi()*150)/prop_pitch;

max_accel = 7; % m/s^2 (maximum longitudinal acceleration)
max_decel = -10; % m/s^2 (maximum longitudinal deceleration)
max_lateral_accel_set = 8; % m/s^2 (maximum lateral acceleration)
max_speed_set = 16; % m/s (maximum speed, ~252 km/h)
boost_speed = 20;
boost_lateral_accel = 20;
DelayTime=0;
BBoost=0 %Initialise with boost off

boostontime = 0;
bboost = 0;
boosttime=0;
torque_start=120;
% Track parameters
num_laps = 2; % Number of continuous laps
longlap = 6;
shortlap = 5;


maxBoostTime = 20; % seconds
boostTimeAvailable = maxBoostTime; % Start with full boost available
boostRequested = false; % Initial state of boost (off)
boostPowerOn = 500; % Extra power provided when boost is on (arbitrary units)
boostPowerOff = 100; % Extra power when boost is off
rboost=0;



% Initialize variables
lap_time = 0; % Total lap time for all laps
total_distance = 0; % Total distance covered
lap_numbers = cell(num_laps, 1);
lap_times = cell(num_laps, 1); % Store individual lap times
lap_distance_record = cell(num_laps, 1); % Record of distance for each lap
lap_speed_record = cell(num_laps, 1); % Record of speed for each lap
lap_time_record = cell(num_laps, 1); % Record of time for each lap
lap_boost_regions = cell(num_laps, 1); % Record of boost regions for each lap
lap_boost_active = cell(num_laps, 1);
lap_boost_request = cell(num_laps, 1);
lap_boost_metric = cell(num_laps, 1);
lap_boost_metric_log = cell(num_laps, 1);
lap_boost_total_log= cell(num_laps, 1);
lap_boost_time_straight_log= cell(num_laps, 1);
lap_boost_time_total_log= cell(num_laps, 1);
lap_boostTimeAvailable= cell(num_laps, 1);
accel_record=[];
height_record=[];
radius_record=[];
boost_record=[];
lap_number=1;
noisefactor=0;
torque=torque_start;


% Simulation loop for each lap
race_time = 0;


speed = 16; % Initial speed
for lap = 1:num_laps % itterate through all laps
    boost_metric=0;
    lap_total_boostontime=0;
    if lap == 1
        xs = xs_start;
        ys = ys_start;
    end

    if lap == longlap
        xs = xs_long;
        ys = ys_long;
    end

    if lap == shortlap
        xs = xs_short;
        ys = ys_short;
    end


    if lap ~= longlap && lap ~= shortlap && lap ~= 1
        xs = xs_race;
        ys = ys_race;
    end

    position = 1; % Reset position to start of the track
    lap_distance = 0; % Distance for current lap
    lap_time_lap = 0; % Time for current lap
    Bdecel = 0;
    boost_regions = [];
    lap_boost_time_straight=0;

    %for race_time =1:10%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
        race_time
    while position < length(xs) %itterate for lenght of lap
        
        %calculate thrust force
        thrust_force=(2*pi()*torque)/prop_pitch;

        % Calculate distance to next point
        distance_to_next = sqrt((xs(position+1) - xs(position))^2 + (ys(position+1) - ys(position))^2);

        % Calculate curvature radius and other parameters
        curvature_radius = distance_to_next / 2;
        curvature_radius = 0.0001;
        angleA = 180;
        R = inf;
        distance_previous_to_next = 0;
        distance_to_previous = 0;
        max_lateral_accel=max_lateral_accel_set;


        if position > 1
            % Add noise to speed for conditions
            r = -1 + (1+1)*rand();
            intensity = .0;
            noisefactor = r * intensity;

            distance_to_previous = sqrt((xs(position-1) - xs(position))^2 + (ys(position-1) - ys(position))^2);
            distance_previous_to_next = sqrt((xs(position+1) - xs(position-1))^2 + (ys(position+1) - ys(position-1))^2);
            x = (distance_to_next^2 + distance_to_previous^2 - distance_previous_to_next^2) / (2 * distance_to_next * distance_to_previous);
            x = max(x, -1);
            x = min(x, 1);
            angleA = acosd(x);
            R = distance_previous_to_next / (2 * sind(180 - angleA));
        end


        % Calculate height of vehicle
        Height = speed / 1250*R;
        Corner_Height=R/150;
        Height = min(Height, 1);
        Height=min(Height,Corner_Height);
        %BInWater =  Height < 0.5;
        height_record=[height_record,Height];
        a1=0.1155;
        a2=0.0450;
        area = a1 + Height * (a2 - a1);


%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
      
% Boost logic function

if race_time>1        
    [BBoost, boostTimeAvailable, DelayTime] = BoostMode(driverboost(floor(race_time)),time_to_next, boostTimeAvailable, DelayTime, maxBoostTime);
end


R_Metric=0;



        % Simulate the power delivered based on boost status
        if BBoost==1   %boostRequested && boostTimeAvailable > 0
            currentBoostPower = boostPowerOn;
            max_speed = boost_speed;
            max_lateral_accel = boost_lateral_accel;
            torque=200;
            lap_total_boostontime=lap_total_boostontime+time_to_next;
            bboost=1;
            if R > 200 || isnan(R)

                lap_boost_time_straight=lap_boost_time_straight+time_to_next;
                R_Metric = 200;
            else
                R_Metric=R;
            end
            

            % Record the boost region
            boost_regions = [boost_regions; position, position+1];

        else
            currentBoostPower = boostPowerOff;
            max_speed = max_speed_set;
            max_lateral_accel = max_lateral_accel_set;
            torque=torque_start;
            bboost=0;

        end
        % end
       


%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
        
        boost_metric=boost_metric+(R_Metric);


        % Apply drag force (simplified drag calculation)
        drag_force =0.5 * 0.3 * area * 1022.5 * speed^2; % Simple drag model
        
        accel=(thrust_force-drag_force)/1500;
        decel=-1*(drag_force)/1500;
        %accel = max_accel - (drag_force / 1500);
        %decel = max_decel + (drag_force / 1500);

        % Update position, distance, and time
        time_to_next = distance_to_next / speed; % Calculate time to travel to the next point
        lap_time_lap = lap_time_lap + time_to_next;
        lap_distance = lap_distance + distance_to_next;
        total_distance = total_distance + distance_to_next;
        race_time = race_time + time_to_next;

        % Record distance and speed for current lap
        lap_distance_record{lap} = [lap_distance_record{lap}; lap_distance];
        lap_speed_record{lap} = [lap_speed_record{lap}; speed];
        lap_time_record{lap} = [lap_time_record{lap}; lap_time_lap];
        lap_boost_active{lap}=[lap_boost_active{lap};bboost];
        lap_boost_request{lap}=[lap_boost_request{lap};rboost];
        lap_boostTimeAvailable{lap}=[lap_boostTimeAvailable{lap};boostTimeAvailable];
        lap_boost_total_log{lap}=[lap_boost_total_log{lap};lap_total_boostontime];

        

        % Update position
        position = position + 1;

        % Apply deceleration if needed (before corners)
        if position < length(xs) && speed > sqrt(max_lateral_accel * R)
            Bdecel = 1;
            accel = decel;
        end
        %decel_record = [decel_record, Bdecel];

        speed = speed + accel * time_to_next; % Update speed based on distance to next point
        %speed = min(speed, max_speed);
        %speed = max(speed, 0);
        speed = speed - noisefactor;

        accel_record=[accel_record,accel];
        radius_record=[radius_record,R];
        boost_record=[boost_record,bboost];
    end

   
    
    % Store the lap time and boost regions
    lap_numbers{lap} = lap;
    lap_times{lap} = lap_time_lap;
    lap_time = lap_time + lap_time_lap;
    lap_boost_regions{lap} = boost_regions;
    lap_boost_metric{lap} = boost_metric/length(xs);
    lap_boost_time_straight_log{lap}=lap_boost_time_straight;
    lap_boost_time_total_log{lap}=lap_total_boostontime;
    lap_boost_metric_log{lap}=[lap_boost_time_straight_log{lap}/lap_boost_time_total_log{lap}];


end
%end









% //////////////////////////////////////////////////////////////////////
% ////////////////////////////// RESULTS  //////////////////////////////

% Display the results
disp(['Total Lap Time for ', num2str(num_laps), ' laps: ', num2str(lap_time), ' seconds']);
disp('Individual Lap Times:');
disp(lap_times);
disp(boost_metric);

% Plot Speed vs. Distance for each lap in separate subplots
figure(1);
clf
for lap = 1:num_laps
    subplot(num_laps,1,lap);
    plot(lap_distance_record{lap}, lap_speed_record{lap}, 'r-', 'LineWidth', 2);
    title(['Speed vs. Distance for Lap ', num2str(lap)]);
    xlabel('Distance (meters)');
    ylabel('Speed (m/s)');
    ylim([0, max_speed_set + 5]);
    grid on;
end

% Plot Speed vs. Time for each lap in separate subplots
figure(2);
clf
for lap = 1:num_laps

    subplot(num_laps,1,lap);
    plot(lap_time_record{lap}, lap_speed_record{lap}, 'r-', 'LineWidth', 2);
    title(['Speed vs. Time for Lap ', num2str(lap)]);
    xlabel('Time (seconds)');
    ylabel('Speed (m/s)');
    ylim([0, boost_speed + 5]);
    grid on;
    hold on
    %plot(SecondsIntoExport,vRaceBird);
    yyaxis right
    plot(lap_time_record{lap}, lap_boost_active{lap}, 'r-', 'LineWidth', 2);
     ylim([0, 10]);
    plot(lap_time_record{lap}, lap_boostTimeAvailable{lap}, 'g-', 'LineWidth', 1);
     ylim([0, 30]);
     ylabel('boost available (s)');
     grid on
    hold off
end

% Plot the track map for each lap in separate subplots
figure(3);
clf
for lap = 1:num_laps

    if lap == 1
        xs = xs_start;
        ys = ys_start;
    end

    if lap == longlap
        xs = xs_long;
        ys = ys_long;
    end
    if lap == shortlap
        xs = xs_short;
        ys = ys_short;
    end    
    
    if lap ~= longlap && lap ~= shortlap && lap ~= 1
        xs = xs_race;
        ys = ys_race;
    end

    subplot(ceil(num_laps/2),2,lap);
    hold on;
    plot(xs, ys, 'b-', 'LineWidth', 2); % Plot the track
    title(['Track Map for Lap ', num2str(lap)]);
    xlabel('X (meters)');
    ylabel('Y (meters)');
    axis equal;
    grid on;

    % Highlight the boost regions
    for i = 1:size(lap_boost_regions{lap}, 1)
        boost_start = lap_boost_regions{lap}(i, 1);
        boost_end = lap_boost_regions{lap}(i, 2);
        plot(xs(boost_start:boost_end), ys(boost_start:boost_end), 'g-', 'LineWidth', 3);
    end

    % Mark the start/finish
    plot(xs(1), ys(1), 'ro', 'MarkerSize', 10, 'MarkerFaceColor', 'r');
    text(xs(1), ys(1), ' Start/Finish', 'VerticalAlignment', 'bottom', 'HorizontalAlignment', 'right');
    hold off;


    % figure(4);
    % clf
    % plot(lap_distance_record{1},height_record)
    % hold on
    % grid on

    
    combinedArray = [lap_numbers, lap_times, lap_boost_metric_log, lap_boost_time_straight_log, lap_boost_time_total_log];
    headers = {'Lap','Lap Time', 'Boost Metric', 'Boost Time On Straight', 'Total Boost Time'};
    result = [headers; combinedArray];
    disp(result);

    % figure(4);
    % clf
    % plot(lap_distance_record{1},lap_time_record{1})
    % title(['Track Map for Lap ', num2str(lap)]);
    % xlabel('X (meters)');
    % ylabel('Y (meters)');
    % axis equal;
    % grid on;

end


% Create a figure to hold the table

fig = figure('Position', [100, 100, 1000, 200]);

% Create the uitable
t = uitable('Parent', fig, ...
            'Data', combinedArray, ...
            'ColumnName', headers, ...
            'RowName', [], ...
            'Position', [20, 20, 800 160], ...
            'ColumnWidth', {150});  % Set the column width

% Optional: Adjust table properties for better appearance
t.FontSize = 12;           % Set font size
t.BackgroundColor = [1 1 1; 0.95 0.95 0.95]; % Set alternating row colors

numericArray = cell2mat(lap_boost_metric_log);
Total_Boost_metric=sum(numericArray)/num_laps;
disp(Total_Boost_metric);
disp(race_time);

